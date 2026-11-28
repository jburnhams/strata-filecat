"""No transaction is open while filecat does slow work (reading a tar's index, hashing, decoding, a scoring call).

On the shared PostgreSQL the server ends a session that sits idle inside a transaction for 2 minutes
(strata_python.db's engine), and an open write transaction blocks every other filecat call on SQLite. Each slow step
is wrapped here to record whether the catalogue's connection was inside a transaction when it ran."""

import zipfile

from test_sensitive import fake_scorer, files
from test_visual import catalogue, pic

from filecat import core, sensitive, visual


def watch(monkeypatch, db, module, name):
    """Replace module.name with a wrapper that records db's transaction state at each call."""
    real = getattr(module, name)
    seen = []

    def wrapped(*a, **k):
        seen.append(db.conn.in_transaction())
        return real(*a, **k)

    monkeypatch.setattr(module, name, wrapped)
    return seen


def test_an_archive_index_is_read_outside_a_transaction(db, tmp_path, monkeypatch):
    core.add_collection(db, "c", roots=[f"data={tmp_path}"])
    with zipfile.ZipFile(tmp_path / "a.zip", "w") as z:
        z.writestr("x.txt", "x")
    seen = watch(monkeypatch, db, core, "read_index")
    core.ingest_archive(db, core.coll(db, "c"), str(tmp_path / "a.zip"))
    assert seen == [False]


def test_files_are_hashed_outside_a_transaction(db, tree, monkeypatch):
    catalogue(db, tree, {"a.bin": lambda p: p.write_bytes(b"a"), "b.bin": lambda p: p.write_bytes(b"b")})
    seen = watch(monkeypatch, db, core, "sha256_file")
    core.hash_pending(db, 30)
    assert seen == [False, False]


def test_images_are_decoded_outside_a_transaction(db, tree, monkeypatch):
    catalogue(db, tree, {"a.png": lambda p: pic(p, 1), "b.png": lambda p: pic(p, 2), "copy.png": lambda p: pic(p, 1)})
    core.hash_pending(db, 30)  # SHA-256 first, so copy.png is a same-batch twin of a.png
    real = visual._work
    n = []
    # the first of the identical pair to be decoded fails (scan order differs by file system), so its twin is decoded too
    twins = ("a.png", "copy.png")
    monkeypatch.setattr(
        visual, "_work", lambda fp: ("error",) if str(fp).endswith(twins) and not n and not n.append(fp) else real(fp)
    )
    seen = watch(monkeypatch, db, visual, "_work")
    visual.hash_pending(db, 30, workers=1)
    assert len(seen) == 3 and not any(seen)  # two decodes, and the twin of the file that failed decoded on its own


def test_files_are_scored_outside_a_transaction(db, tree, monkeypatch):
    catalogue(db, tree, files(("a", 90), ("b", 5)))
    state = []
    score = fake_scorer([])

    def scorer(paths):
        state.append(db.conn.in_transaction())
        return score(paths)

    sensitive.score_pending(db, 30, scorer=scorer)
    assert state == [False]
