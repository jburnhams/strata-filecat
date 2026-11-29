import pytest
from test_sensitive import files
from test_visual import catalogue, pic

from filecat import browse, core, sensitive, visual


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


def test_look_alikes_are_found_by_phash_and_copies_are_left_out(db, tree):
    catalogue(
        db,
        tree,
        {
            "a.png": lambda p: pic(p, 1, (400, 300)),
            "a_small.jpg": lambda p: pic(p, 1, (100, 75), quality=60),
            "copy.png": lambda p: pic(p, 1, (400, 300)),
            "b.png": lambda p: pic(p, 2, (400, 300)),
        },
    )
    core.hash_pending(db, 30)
    visual.hash_pending(db, 30, workers=1)
    ids = {r.path: r.id for r in browse.list_files(db, browse.Filters())[0]}
    got = {r.path: d for r, d in browse.similar(db, ids["a.png"])}
    assert (
        set(got) == {"a_small.jpg"} and got["a_small.jpg"] <= 6
    )  # the copy is not a look-alike; the other picture is far
    assert browse.similar(db, ids["b.png"]) == []  # a different picture is far
    assert browse.similar(db, 99999) == []


def test_a_file_with_no_hash_has_no_look_alikes(db, tree):
    catalogue(db, tree, {"notes.txt": lambda p: p.write_text("hi")})
    (r,) = browse.list_files(db, browse.Filters())[0]
    assert browse.similar(db, r.id) == []


def test_duplicate_groups_most_wasteful_first_and_paged(db, tree):
    big = lambda p: p.write_bytes(b"x" * 5000)
    catalogue(
        db,
        tree,
        {
            "a1.bin": big,
            "a2.bin": big,
            "a3.bin": big,
            "b1.bin": lambda p: p.write_bytes(b"y" * 800),
            "b2.bin": lambda p: p.write_bytes(b"y" * 800),
            "u.bin": lambda p: p.write_bytes(b"z"),
        },
    )
    core.hash_pending(db, 30)
    groups, nxt = browse.duplicates(db)
    assert [(g.copies, g.size, g.wasted) for g in groups] == [(3, 5000, 10000), (2, 800, 800)] and nxt is None
    assert sorted(f.path for f in groups[0].files) == ["a1.bin", "a2.bin", "a3.bin"]
    first, nxt = browse.duplicates(db, limit=1)
    assert [g.copies for g in first] == [3] and nxt
    rest, nxt2 = browse.duplicates(db, after=nxt, limit=1)
    assert [g.copies for g in rest] == [2] and nxt2 is None
    assert [g.copies for g in browse.duplicates(db, min_size=1000)[0]] == [3]
    assert browse.duplicates(db, across=True)[0] == []  # one collection only
    assert [g.copies for g in browse.duplicates(db, collection="c")[0]] == [3, 2]
    with pytest.raises(ValueError, match="bad cursor"):
        browse.duplicates(db, after="zz")


def test_distance_zero_finds_only_the_same_hash_even_for_a_negative_hash(db, tree):
    # a hash with the top bit set is a negative BIGINT; a 64-bit unsigned mask would overflow SQLite's integer
    catalogue(
        db,
        tree,
        {
            "a.png": lambda p: pic(p, 1, (400, 300)),
            "a2.png": lambda p: pic(p, 1, (400, 300)),
            "b.png": lambda p: pic(p, 2),
        },
    )
    core.hash_pending(db, 30)
    visual.hash_pending(db, 30, workers=1)
    db.execute(
        "UPDATE visual_hashes SET hash=-5 WHERE file_id IN (SELECT id FROM files WHERE path IN ('a.png','b.png'))"
    )
    db.commit()
    ids = {r.path: r.id for r in browse.list_files(db, browse.Filters())[0]}
    assert [(r.path, d) for r, d in browse.similar(db, ids["a.png"], max_dist=0)] == [("b.png", 0)]


def test_a_collections_duplicate_set_lists_that_collections_copies(db, tree):
    from filecat import core as c

    same = lambda p: p.write_bytes(b"q" * 3000)  # noqa: E731
    catalogue(db, tree, {"x1.bin": same, "x2.bin": same}, "alpha")
    root = tree("beta", {})
    root.mkdir(exist_ok=True)
    (root / "y.bin").write_bytes(b"q" * 3000)
    c.add_collection(db, "beta", roots=[f"r={root}"])
    c.scan_root(db, c.coll(db, "beta"), "r", str(root))
    core.hash_pending(db, 30)
    (g,), _ = browse.duplicates(db, collection="alpha")
    assert g.copies == 2 and sorted(f.path for f in g.files) == ["x1.bin", "x2.bin"]
    (g,), _ = browse.duplicates(db)
    assert g.copies == 3 and {f.collection for f in g.files} == {"alpha", "beta"}
