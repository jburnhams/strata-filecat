"""A `sensitive` score (0-1) for files: how likely the picture shows nudity or sexual content, computed by the
`nsfw` role of a strata-models service (https://github.com/jburnhams/strata-models) so that every collection (photo
libraries, chat and social exports, phone backups) can be filtered or reviewed the same way. filecat sends the service
file paths in batches and stores one float per file row and model; it never moves, hides or deletes anything.

A score near 0 is ordinary, near 1 is sensitive, and in between is doubtful (statues and art prints land there). Which
cut-off means "hide it" is the caller's choice, so only the number is stored: `SELECT ... WHERE s.score >= 0.8`.
`model` is the service's registry key (it is part of the row's key, so a better model is scored beside the old one, not
over it). The default is the service's own default for the role.

Same bytes score once: a file with the same SHA-256 as an already scored file copies its score (needs the SHA-256
pass to have run). Unreadable files are stored with state 'error' or 'unsupported' and not retried every slice.
Formats are whatever the service's Pillow opens; camera RAW is not covered yet (see docs/progress.md).
Video: ffmpeg grabs FRAMES pictures at fixed fractions of the duration, the service scores each, and the file's score is
the highest frame (one sensitive scene is enough), with `frames` saying how many were scored. A clip can still hide a
short scene between the sampled frames; more frames cost more time. Needs ffmpeg and ffprobe on the PATH, else videos
are left pending.
The service is reached through the `sensitive` extra (strata-python's models client); tests and other callers can pass
any `scorer(paths) -> [{'sensitive': float} | {'error': str}]` instead.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import time

from .visual import EXTS

VIDEO_EXTS = (".mp4", ".m4v", ".mov", ".mkv", ".avi", ".wmv", ".webm", ".3gp", ".mpg", ".mpeg", ".mts", ".m2ts", ".flv")
FRAMES = (0.1, 0.3, 0.5, 0.7, 0.9)
DEFAULT_MODEL = "nsfw-marqo-384"
APP = "strata-filecat"
BATCH = 32


def pending_where():
    ext = " OR ".join(f"LOWER(f.path) LIKE '%{e}'" for e in EXTS + (VIDEO_EXTS if shutil.which("ffmpeg") else ()))
    return (
        f"f.current=1 AND f.state='ok' AND ({ext}) AND NOT EXISTS "
        "(SELECT 1 FROM sensitive_scores s WHERE s.file_id=f.id AND s.model=?)"
    )


class ServiceDown(Exception):
    """The scoring service stopped answering during a run."""


def service_scorer(model=None):
    """Scores through the strata-models service (low priority: this is background work behind interactive jobs)."""
    from strata_python.clients import models  # standard library only; strata-python is a dependency for its db anyway

    if not models.available():
        sys.exit("the strata-models service is not running (STRATA_MODELS_URL says where it should be)")

    def score(paths):
        try:
            return models.run("nsfw", {"paths": paths}, APP, priority="low", model=model, timeout=1800)["items"]
        except models.Unavailable as e:
            raise ServiceDown(str(e)) from e

    return score


def is_video(path):
    return path.lower().endswith(VIDEO_EXTS)


def video_frames(path, out_dir, fractions=FRAMES):
    """Paths of frames cut from a video at `fractions` of its duration (fewer if some cannot be decoded; none = unreadable)."""
    try:
        dur = float(
            subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                capture_output=True,
                text=True,
                timeout=60,
                check=True,
            ).stdout.strip()
        )
    except (subprocess.SubprocessError, ValueError, OSError):
        return []
    got = []
    for i, f in enumerate(fractions):
        out = os.path.join(out_dir, f"f{i}.jpg")
        try:
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-y",
                    "-ss",
                    f"{dur * f:.2f}",
                    "-i",
                    path,
                    "-frames:v",
                    "1",
                    "-q:v",
                    "3",
                    out,
                ],
                capture_output=True,
                timeout=120,
                check=True,
            )
        except (subprocess.SubprocessError, OSError):
            continue
        if (
            os.path.exists(out) and os.path.getsize(out) > 0
        ):  # ffmpeg can exit 0 and write nothing (a seek past a short stream)
            got.append(out)
    return got


def score_video(path, scorer):
    """(score, frames) of a video, or None when no frame could be read or scored."""
    with tempfile.TemporaryDirectory(prefix="filecat-frames-") as d:
        frames = video_frames(path, d)
        if not frames:
            return None
        scores = [i["sensitive"] for i in scorer(frames) if "sensitive" in i]
    return (max(scores), len(scores)) if scores else None


def _reuse(c, sha, model):
    if sha is None:
        return None
    return c.execute(
        "SELECT s.score,s.frames FROM files f JOIN sensitive_scores s ON s.file_id=f.id "
        "WHERE f.sha256=? AND f.current=1 AND s.model=? AND s.state='ok' LIMIT 1",
        (sha, model),
    ).fetchone()


def score_pending(c, seconds, only=None, scorer=None, model=DEFAULT_MODEL, batch=BATCH, stop_when=None):
    """Score current files on disk that have no score for `model`, until the time budget is spent (resumable)."""
    from .core import coll, should_yield

    scorer = scorer or service_scorer(model)
    end = time.time() + seconds
    done = bad = reused = 0
    last = 0
    yst = {"t": 0.0, "y": False}
    paths = {(cid, label): p for cid, label, p in c.execute("SELECT collection_id,label,path FROM roots")}
    q = (
        "SELECT f.id,f.collection_id,f.root,f.path,f.sha256 FROM files f WHERE "
        + pending_where()
        + (" AND f.collection_id=%d" % coll(c, only)["id"] if only else "")
        + " AND f.id>? ORDER BY f.id LIMIT 500"
    )
    try:
        while time.time() < end:
            rows = c.execute(q, (model, last)).fetchall()
            c.commit()
            if not rows:
                break
            last = rows[-1][0]
            todo = []  # (file id, full path)
            owners = {}  # sha -> file id being scored in this slice
            twins = []  # (file id, owner id)
            for fid, cid, root, path, sha in rows:
                if should_yield(stop_when, yst):
                    end = 0
                    break
                base = paths.get((cid, root))
                fp = os.path.join(base, path) if base else None
                if fp is None or not os.path.exists(fp):
                    continue  # not on disk (yet): left pending
                r = _reuse(c, sha, model)
                if r:
                    c.execute(
                        "INSERT INTO sensitive_scores(file_id,model,state,score,frames) VALUES(?,?,?,?,?)",
                        (fid, model, "ok", r[0], r[1]),
                    )
                    reused += 1
                    done += 1
                elif sha is not None and sha in owners:
                    twins.append((fid, owners[sha]))
                else:
                    if sha is not None:
                        owners[sha] = fid
                    todo.append((fid, fp))
            c.commit()
            for fid, fp in [t for t in todo if is_video(t[1])]:
                if time.time() >= end:
                    break
                res = score_video(fp, scorer)
                if res:
                    c.execute(
                        "INSERT INTO sensitive_scores(file_id,model,state,score,frames) VALUES(?,?,?,?,?)",
                        (fid, model, "ok", res[0], res[1]),
                    )
                    done += 1
                else:
                    c.execute("INSERT INTO sensitive_scores(file_id,model,state) VALUES(?,?,?)", (fid, model, "error"))
                    bad += 1
                c.commit()
            todo = [t for t in todo if not is_video(t[1])]
            for i in range(0, len(todo), batch):
                if time.time() >= end:
                    break
                chunk = todo[i : i + batch]
                for (fid, _), item in zip(chunk, scorer([fp for _, fp in chunk])):
                    if "sensitive" in item:
                        c.execute(
                            "INSERT INTO sensitive_scores(file_id,model,state,score) VALUES(?,?,?,?)",
                            (fid, model, "ok", float(item["sensitive"])),
                        )
                        done += 1
                    else:  # a bad file is tried once, like the hashes
                        st = "unsupported" if "UnidentifiedImageError" in str(item.get("error")) else "error"
                        c.execute("INSERT INTO sensitive_scores(file_id,model,state) VALUES(?,?,?)", (fid, model, st))
                        bad += 1
                c.commit()
            for fid, owner in twins:  # same bytes as a file scored just above
                r = c.execute(
                    "SELECT state,score,frames FROM sensitive_scores WHERE file_id=? AND model=?", (owner, model)
                ).fetchone()
                if r is None or r[0] == "error":
                    continue  # left pending: the next slice tries this path itself
                c.execute(
                    "INSERT INTO sensitive_scores(file_id,model,state,score) VALUES(?,?,?,?)", (fid, model, r[0], r[1])
                )
                reused += 1
                done += r[0] == "ok"
            c.commit()
    except (
        ServiceDown
    ) as e:  # a restart of the models service mid-run is not a failure: what is stored stays, tomorrow carries on
        c.rollback()
        print(f"sensitive: stopped early, {e}")
    left = c.execute("SELECT COUNT(*) FROM files f WHERE " + pending_where(), (model,)).fetchone()[0]
    print(
        f"sensitive: {done} files scored ({reused} reused from identical files), {bad} unreadable; still to score: {left}"
    )
    return done


def summary(c, cid, model=None):
    """(files scored, unreadable, at least 0.5, at least 0.9) for a collection's current files."""
    cond, args = ("", ()) if model is None else (" AND s.model=?", (model,))
    return c.execute(
        "SELECT COUNT(*),COALESCE(SUM(CASE WHEN s.state='ok' THEN 0 ELSE 1 END),0),"
        "COALESCE(SUM(CASE WHEN s.score>=0.5 THEN 1 ELSE 0 END),0),COALESCE(SUM(CASE WHEN s.score>=0.9 THEN 1 ELSE 0 END),0) "
        "FROM sensitive_scores s JOIN files f ON f.id=s.file_id WHERE f.collection_id=? AND f.current=1" + cond,
        (cid, *args),
    ).fetchone()
