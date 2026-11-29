import os

import pytest
from test_visual import catalogue, pic

from filecat import core, report, sensitive


def fake_scorer(calls, bad=()):
    """Scores a file by its name: 'x_90.png' -> 0.9, like the service answering for each path in order."""

    def score(paths):
        calls.append(list(paths))
        return [
            {"error": "UnidentifiedImageError: no"} if p.endswith(bad) and bad else {"sensitive": int(p[-6:-4]) / 100}
            for p in paths
        ]

    return score


def files(*specs):
    return {f"{n}_{s:02d}.png": (lambda i: lambda p: pic(p, i))(i) for i, (n, s) in enumerate(specs, 1)}


def test_scores_are_stored_per_file_and_model_and_not_redone(db, tree, capsys):
    catalogue(db, tree, files(("a", 90), ("b", 5), ("c", 50)))
    calls = []
    assert sensitive.score_pending(db, 30, scorer=fake_scorer(calls)) == 3
    got = dict(db.execute("SELECT f.path,s.score FROM sensitive_scores s JOIN files f ON f.id=s.file_id").fetchall())
    assert got == {"a_90.png": 0.9, "b_05.png": 0.05, "c_50.png": 0.5}
    assert sensitive.score_pending(db, 30, scorer=fake_scorer(calls)) == 0 and len(calls) == 1  # nothing pending
    assert sensitive.score_pending(db, 30, scorer=fake_scorer(calls), model="other") == 3  # a new model scores beside
    assert db.execute("SELECT COUNT(*) FROM sensitive_scores").fetchone()[0] == 6
    assert "still to score: 0" in capsys.readouterr().out


def test_batches_and_unreadable_files_are_recorded_once(db, tree):
    catalogue(db, tree, files(("a", 10), ("b", 20), ("c", 30)) | {"junk.png": lambda p: p.write_bytes(b"x")})
    calls = []
    assert sensitive.score_pending(db, 30, scorer=fake_scorer(calls, bad=("junk.png",)), batch=2) == 3
    assert [len(c) for c in calls] == [2, 2]
    assert db.execute(
        "SELECT s.state,s.score FROM sensitive_scores s JOIN files f ON f.id=s.file_id WHERE f.path='junk.png'"
    ).fetchone() == ("unsupported", None)
    assert sensitive.score_pending(db, 30, scorer=fake_scorer(calls)) == 0  # not retried


def test_identical_files_copy_the_score(db, tree, capsys):
    catalogue(
        db, tree, {"a_90.png": lambda p: pic(p, 1), "copy_90.png": lambda p: pic(p, 1), "o_10.png": lambda p: pic(p, 2)}
    )
    core.hash_pending(db, 30)
    capsys.readouterr()
    calls = []
    assert sensitive.score_pending(db, 30, scorer=fake_scorer(calls)) == 3
    assert sum(len(c) for c in calls) == 2 and "1 reused" in capsys.readouterr().out


def test_only_images_on_disk_and_the_summary(db, tree, capsys):
    cl = catalogue(db, tree, files(("a", 95), ("b", 60), ("c", 1)) | {"notes.txt": lambda p: p.write_text("hi")})
    sensitive.score_pending(db, 30, only="c", scorer=fake_scorer([]))
    assert sensitive.summary(db, cl["id"]) == (3, 0, 2, 1)
    report.report(db, "c")
    assert (
        "sensitive scores: 3 image files (0 unreadable), 2 at 0.5 or more, 1 at 0.9 or more" in capsys.readouterr().out
    )


def test_a_video_scores_as_its_highest_frame(db, tree, monkeypatch, capsys):
    catalogue(db, tree, {"clip.mp4": lambda p: p.write_bytes(b"v"), "bad.mkv": lambda p: p.write_bytes(b"w")})
    monkeypatch.setattr(sensitive.shutil, "which", lambda n: "/usr/bin/" + n)

    def frames(path, out_dir, fractions=sensitive.FRAMES):
        if path.endswith("bad.mkv"):
            return []
        return [f"{out_dir}/f{i}_{s:02d}.png" for i, s in enumerate((10, 80, 30))]

    monkeypatch.setattr(sensitive, "video_frames", frames)
    assert sensitive.score_pending(db, 30, scorer=fake_scorer([])) == 1
    ok = db.execute(
        "SELECT s.score,s.frames FROM sensitive_scores s JOIN files f ON f.id=s.file_id WHERE f.path='clip.mp4'"
    ).fetchone()
    assert ok == (0.8, 3)
    assert db.execute(
        "SELECT s.state FROM sensitive_scores s JOIN files f ON f.id=s.file_id WHERE f.path='bad.mkv'"
    ).fetchone() == ("error",)


def test_videos_are_left_alone_without_ffmpeg(db, tree, monkeypatch):
    catalogue(db, tree, {"clip.mp4": lambda p: p.write_bytes(b"v")})
    monkeypatch.setattr(sensitive.shutil, "which", lambda n: None)
    assert sensitive.score_pending(db, 30, scorer=fake_scorer([])) == 0
    assert db.execute("SELECT COUNT(*) FROM sensitive_scores").fetchone()[0] == 0


def test_a_video_frame_ffmpeg_did_not_write_is_skipped(tmp_path, monkeypatch):
    # ffmpeg exits 0 without writing a file when a seek lands past the end of a short stream: that frame is skipped, the run goes on
    probe = type("P", (), {"stdout": "1.0\n"})()

    def run(cmd, **kw):
        if cmd[0] == "ffmpeg" and not cmd[-1].endswith(("f0.jpg", "f2.jpg")):
            return None  # writes nothing
        if cmd[0] == "ffmpeg":
            open(cmd[-1], "wb").write(b"jpeg")
        return probe

    monkeypatch.setattr(sensitive.subprocess, "run", run)
    assert [os.path.basename(f) for f in sensitive.video_frames("clip.mp4", str(tmp_path))] == ["f0.jpg", "f2.jpg"]


def test_a_service_that_stops_answering_ends_the_run_cleanly_and_keeps_what_was_scored(db, tree, capsys):
    catalogue(db, tree, files(("a", 90), ("b", 5), ("c", 50)))
    calls = []

    def flaky(paths):
        calls.append(paths)
        if len(calls) > 1:
            raise sensitive.ServiceDown("strata-models is not reachable")
        return [{"sensitive": 0.5}] * len(paths)

    assert sensitive.score_pending(db, 30, scorer=flaky, batch=2) == 2  # the first batch of two is kept
    assert "stopped early, strata-models is not reachable" in capsys.readouterr().out
    assert db.execute("SELECT COUNT(*) FROM sensitive_scores").fetchone()[0] == 2
    assert sensitive.score_pending(db, 30, scorer=fake_scorer([])) == 1  # the next run carries on with the third


def test_the_service_scorer_turns_an_unreachable_service_into_servicedown(monkeypatch):
    from strata_python.clients import models

    monkeypatch.setattr(models, "available", lambda *a, **k: True)

    def unreachable(*a, **k):
        raise models.Unavailable("no route")

    monkeypatch.setattr(models, "run", unreachable)
    with pytest.raises(sensitive.ServiceDown, match="no route"):
        sensitive.service_scorer()(["/x.jpg"])
