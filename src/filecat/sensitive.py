"""A `sensitive` score (0-1) for image files: how likely the picture shows nudity or sexual content, computed by the
`nsfw` role of a strata-models service (https://github.com/jburnhams/strata-models) so that every collection (photo
libraries, chat and social exports, phone backups) can be filtered or reviewed the same way. filecat sends the service
file paths in batches and stores one float per file row and model; it never moves, hides or deletes anything.

A score near 0 is ordinary, near 1 is sensitive, and in between is doubtful (statues and art prints land there). Which
cut-off means "hide it" is the caller's choice, so only the number is stored: `SELECT ... WHERE s.score >= 0.8`.
`model` is the service's registry key (it is part of the row's key, so a better model is scored beside the old one, not
over it). The default is the service's own default for the role.

Same bytes score once: a file with the same SHA-256 as an already scored file copies its score (needs the SHA-256
pass to have run). Unreadable files are stored with state 'error' or 'unsupported' and not retried every slice.
Formats are whatever the service's Pillow opens; video and camera RAW are not covered yet (see docs/progress.md).
The service is reached through the `sensitive` extra (strata-python's models client); tests and other callers can pass
any `scorer(paths) -> [{'sensitive': float} | {'error': str}]` instead.
"""

import os
import sys
import time

from .visual import EXTS

DEFAULT_MODEL = "nsfw-marqo-384"
APP = "strata-filecat"
BATCH = 32


def pending_where():
    ext = " OR ".join(f"LOWER(f.path) LIKE '%{e}'" for e in EXTS)
    return (
        f"f.current=1 AND f.state='ok' AND ({ext}) AND NOT EXISTS "
        "(SELECT 1 FROM sensitive_scores s WHERE s.file_id=f.id AND s.model=?)"
    )


def service_scorer(model=None):
    """Scores through the strata-models service (low priority: this is background work behind interactive jobs)."""
    try:
        from strata_python.clients import models
    except ImportError:
        sys.exit("sensitive scoring needs the strata-models client: pip install 'strata-filecat[sensitive]'")
    if not models.available():
        sys.exit("the strata-models service is not running (STRATA_MODELS_URL says where it should be)")

    def score(paths):
        return models.run("nsfw", {"paths": paths}, APP, priority="low", model=model, timeout=1800)["items"]

    return score


def _reuse(c, sha, model):
    if sha is None:
        return None
    return c.execute(
        "SELECT s.score FROM files f JOIN sensitive_scores s ON s.file_id=f.id "
        "WHERE f.sha256=? AND f.current=1 AND s.model=? AND s.state='ok' LIMIT 1",
        (sha, model),
    ).fetchone()


def score_pending(c, seconds, only=None, scorer=None, model=DEFAULT_MODEL, batch=BATCH, stop_when=None):
    """Score current image files on disk that have no score for `model`, until the time budget is spent (resumable)."""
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
                    "INSERT INTO sensitive_scores(file_id,model,state,score) VALUES(?,?,?,?)", (fid, model, "ok", r[0])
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
                "SELECT state,score FROM sensitive_scores WHERE file_id=? AND model=?", (owner, model)
            ).fetchone()
            if r is None or r[0] == "error":
                continue  # left pending: the next slice tries this path itself
            c.execute(
                "INSERT INTO sensitive_scores(file_id,model,state,score) VALUES(?,?,?,?)", (fid, model, r[0], r[1])
            )
            reused += 1
            done += r[0] == "ok"
        c.commit()
    left = c.execute("SELECT COUNT(*) FROM files f WHERE " + pending_where(), (model,)).fetchone()[0]
    print(
        f"sensitive: {done} images scored ({reused} reused from identical files), {bad} unreadable; still to score: {left}"
    )
    return done


def summary(c, cid, model=None):
    """(images scored, unreadable, at least 0.5, at least 0.9) for a collection's current files."""
    cond, args = ("", ()) if model is None else (" AND s.model=?", (model,))
    return c.execute(
        "SELECT COUNT(*),COALESCE(SUM(CASE WHEN s.state='ok' THEN 0 ELSE 1 END),0),"
        "COALESCE(SUM(CASE WHEN s.score>=0.5 THEN 1 ELSE 0 END),0),COALESCE(SUM(CASE WHEN s.score>=0.9 THEN 1 ELSE 0 END),0) "
        "FROM sensitive_scores s JOIN files f ON f.id=s.file_id WHERE f.collection_id=? AND f.current=1" + cond,
        (cid, *args),
    ).fetchone()
