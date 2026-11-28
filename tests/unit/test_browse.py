import pytest
from test_sensitive import files
from test_visual import catalogue, pic

from filecat import browse, core, sensitive


def scored(db, tree, specs, name="c"):
    cl = catalogue(db, tree, files(*specs), name)
    sensitive.score_pending(db, 30, scorer=lambda ps: [{"sensitive": int(p[-6:-4]) / 100} for p in ps])
    core.hash_pending(db, 30)
    return cl


def names(rows):
    """The paths, in the order given; the tests that do not sort by path compare sorted(...), because the order a scan
    finds files in (so their ids) depends on the file system."""
    return [r.path for r in rows]


def test_lists_files_with_score_and_filters_by_score_and_text(db, tree):
    scored(db, tree, [("a", 90), ("b", 5), ("c", 50)])
    rows, nxt = browse.list_files(db, browse.Filters())
    # the order a scan finds files in (so their ids) depends on the file system: compare sets, or sort
    assert sorted(names(rows)) == ["a_90.png", "b_05.png", "c_50.png"] and nxt is None
    by = {r.path: r for r in rows}
    assert [by[n].sensitive for n in ("a_90.png", "b_05.png", "c_50.png")] == [0.9, 0.05, 0.5]
    assert by["a_90.png"].kind == "image" and len(by["a_90.png"].sha256 or "") == 64
    assert sorted(names(browse.list_files(db, browse.Filters(min_sensitive=0.5))[0])) == ["a_90.png", "c_50.png"]
    assert names(browse.list_files(db, browse.Filters(max_sensitive=0.1))[0]) == ["b_05.png"]
    assert names(browse.list_files(db, browse.Filters(q="B_0"))[0]) == ["b_05.png"]
    assert names(browse.list_files(db, browse.Filters(q="%"))[0]) == []  # a wildcard is taken literally
    assert (
        browse.count_files(db, browse.Filters(kind="image")) == 3
        and browse.count_files(db, browse.Filters(kind="video")) == 0
    )


def test_unscored_files_are_listed_and_can_be_picked(db, tree):
    catalogue(db, tree, files(("a", 90), ("b", 5)) | {"notes.txt": lambda p: p.write_text("hi")})
    assert browse.count_files(db, browse.Filters()) == 3
    assert (
        browse.count_files(db, browse.Filters(scored=False)) == 3
        and browse.count_files(db, browse.Filters(scored=True)) == 0
    )
    assert names(browse.list_files(db, browse.Filters(kind="other"))[0]) == ["notes.txt"]


@pytest.mark.parametrize("sort", ["id", "path", "size", "sensitive"])
def test_paging_with_a_cursor_visits_every_row_once_in_order(db, tree, sort):
    scored(db, tree, [("a", 50), ("b", 50), ("c", 10), ("d", 90), ("e", 50)])
    seen, cur = [], None
    while True:
        rows, cur = browse.list_files(db, browse.Filters(sort=sort), cur, limit=2)
        seen += names(rows)
        if cur is None:
            break
    assert sorted(seen) == sorted(["a_50.png", "b_50.png", "c_10.png", "d_90.png", "e_50.png"]) and len(set(seen)) == 5
    if sort == "sensitive":
        assert seen[0] == "d_90.png" and seen[-1] == "c_10.png"
    if sort == "path":
        assert seen == sorted(seen)


def test_bad_arguments_are_refused(db):
    for fl, msg in ((browse.Filters(sort="x"), "sort is"), (browse.Filters(kind="x"), "kind is")):
        with pytest.raises(ValueError, match=msg):
            browse.list_files(db, fl)
    with pytest.raises(ValueError, match="bad cursor"):
        browse.list_files(db, browse.Filters(), "nope")


def test_copies_and_collections(db, tree):
    cl = catalogue(
        db, tree, {"a_90.png": lambda p: pic(p, 1), "copy_90.png": lambda p: pic(p, 1), "o_10.png": lambda p: pic(p, 2)}
    )
    core.hash_pending(db, 30)
    sensitive.score_pending(db, 30, scorer=lambda ps: [{"sensitive": 0.3}] * len(ps))
    row = next(r for r in browse.list_files(db, browse.Filters())[0] if r.path == "a_90.png")
    assert sorted(names(browse.copies(db, row.sha256))) == ["a_90.png", "copy_90.png"]
    (info,) = browse.collections(db)
    assert info["name"] == "c" and info["files"] == 3 and info["scored"] == 3 and info["roots"] == ["r"]
    assert browse.get_file(db, row.id).path == "a_90.png" and browse.get_file(db, 99999) is None
    assert cl["id"]


def test_disk_path_stays_inside_the_root(db, tree, tmp_path):
    catalogue(db, tree, files(("a", 90)))
    (r,) = browse.list_files(db, browse.Filters())[0]
    assert browse.disk_path(db, r).endswith("a_90.png")
    outside = tmp_path / "secret.png"
    outside.write_bytes(b"x")
    assert browse.disk_path(db, browse.Row(**{**r.__dict__, "path": "../secret.png"})) is None
    assert browse.disk_path(db, browse.Row(**{**r.__dict__, "collection": "nope"})) is None
    assert browse.disk_path(db, browse.Row(**{**r.__dict__, "path": "missing.png"})) is None
