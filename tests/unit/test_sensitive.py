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
