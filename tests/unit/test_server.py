import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from test_sensitive import files
from test_visual import catalogue, pic

from filecat import core, sensitive, thumbs, visual
from filecat.server import app as server


@pytest.fixture
def client(db, tree, tmp_path, monkeypatch):
    monkeypatch.setenv("FILECAT_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("FILECAT_THUMB_CACHE", str(tmp_path / "cache"))
    catalogue(db, tree, files(("a", 90), ("b", 5), ("c", 50)) | {"notes.txt": lambda p: p.write_text("hi")})
    sensitive.score_pending(db, 30, scorer=lambda ps: [{"sensitive": int(p[-6:-4]) / 100} for p in ps])
    core.hash_pending(db, 30)
    visual.hash_pending(db, 30, workers=1)
    return TestClient(server.create_app())


def ids(client, **params):
    return {i["name"]: i for i in client.get("/api/files", params=params).json()["items"]}


def test_collections_and_files(client):
    (c,) = client.get("/api/collections").json()
    assert c["name"] == "c" and c["files"] == 4 and c["scored"] == 3
    page = client.get("/api/files", params={"limit": 2}).json()
    assert len(page["items"]) == 2 and page["next"] and page["total"] == 4
    rest = client.get("/api/files", params={"limit": 2, "after": page["next"]}).json()
    assert len(rest["items"]) == 2 and rest["next"] is None and rest["total"] is None
    assert set(ids(client, min_sensitive=0.5)) == {"a_90.png", "c_50.png"}
    a = ids(client)["a_90.png"]
    assert a["blurred"] is True and a["kind"] == "image" and len(a["phash"]) == 16
    assert ids(client)["b_05.png"]["blurred"] is False and ids(client)["notes.txt"]["sensitive"] is None


def test_bad_query_is_a_400_and_a_422(client):
    assert client.get("/api/files", params={"after": "zzz"}).status_code == 400
    assert client.get("/api/files", params={"sort": "nope"}).status_code == 422
    assert client.get("/api/files/9999").status_code == 404


def test_detail_lists_copies(client):
    fid = ids(client)["a_90.png"]["id"]
    d = client.get(f"/api/files/{fid}").json()
    assert d["file"]["id"] == fid and d["copies"] == []


def dims(resp):
    return Image.open(io.BytesIO(resp.content)).size


def test_sensitive_thumbnails_are_blurred_and_the_clear_link_comes_only_with_a_blurred_one(client):
    a, b = ids(client)["a_90.png"], ids(client)["b_05.png"]
    blurred, revealed = client.get(a["thumb"]), client.get(a["thumb_revealed"])
    assert blurred.status_code == revealed.status_code == 200 and blurred.headers["content-type"] == "image/jpeg"
    assert blurred.content != revealed.content
    assert a["thumb"].endswith("-small-b.jpg") and a["preview"].endswith("-large-b.jpg")
    assert b["thumb"].endswith("-small-r.jpg") and b["thumb_revealed"] is None and b["preview_revealed"] is None
    assert max(dims(client.get(b["preview"]))) <= 1600 and max(dims(client.get(b["thumb"]))) <= 320
    assert blurred.headers["cache-control"].endswith("immutable")  # a link names its picture for good


def test_pictures_are_served_without_the_database(client, monkeypatch):
    from sqlalchemy.engine import Connection

    listed = list(ids(client).values())
    for f in listed:  # first fetch: made from the file, which asks where it is once
        for k in ("thumb", "preview", "thumb_revealed", "preview_revealed"):
            if f[k]:
                assert client.get(f[k]).status_code == 200

    def refuse(*_a, **_k):
        raise AssertionError("a picture request asked the database")

    with monkeypatch.context() as m:  # undone here, before the test database is dropped (on Postgres that runs SQL)
        m.setattr(Connection, "execute", refuse)
        for f in listed:
            for k in ("thumb", "preview", "thumb_revealed", "preview_revealed"):
                if f[k]:
                    assert client.get(f[k]).status_code == 200


def test_links_cannot_be_made_up(client):
    a = ids(client)["a_90.png"]
    sig, path = a["thumb"].removeprefix("/api/thumbs/").split("/", 1)
    revealed = path.replace("-small-b", "-small-r")
    assert (
        client.get(f"/api/thumbs/{sig}/{revealed}").status_code == 404
    )  # the blurred link's signature reveals nothing
    assert client.get(f"/api/thumbs/{sig}x/{path}").status_code == 404
    assert client.get(f"/api/thumbs/{sig}/../{path}").status_code == 404


def test_a_threshold_change_applies_at_once(client, monkeypatch):
    monkeypatch.setenv("FILECAT_SENSITIVE_THRESHOLD", "0.95")
    assert ids(client)["a_90.png"]["blurred"] is False


def test_things_without_a_picture_have_no_thumbnail(client):
    n = ids(client)["notes.txt"]
    assert n["thumb"] is None and n["preview"] is None


def test_thumbnail_rendering(tmp_path):
    pic(tmp_path / "x.png", 3, (800, 600))
    plain, blurred = (
        thumbs.render(str(tmp_path / "x.png"), 200, False),
        thumbs.render(str(tmp_path / "x.png"), 200, True),
    )
    assert Image.open(io.BytesIO(plain)).size == (200, 150) == Image.open(io.BytesIO(blurred)).size and plain != blurred
    (tmp_path / "bad.png").write_bytes(b"nope")
    for p in ("bad.png", "x.txt"):
        with pytest.raises(thumbs.NoThumbnail):
            thumbs.render(str(tmp_path / p), 100, False)
    assert (
        thumbs.kind_of("a/B.MP4") == "video" and thumbs.kind_of("a.HEIC") == "image" and thumbs.kind_of("a") == "other"
    )
    assert thumbs.cache_path(1234, "small", True) == "1/1234-small-b.jpg"
    assert thumbs.parse_cache_path("1/1234-small-b.jpg") == (1234, "small", True)
    assert (
        thumbs.parse_cache_path("2/1234-small-b.jpg") is None and thumbs.parse_cache_path("1/1234-huge-b.jpg") is None
    )


def test_a_video_thumbnail_comes_from_a_frame(tmp_path, monkeypatch):
    pic(tmp_path / "f.jpg", 4, (320, 240))
    monkeypatch.setattr(thumbs, "_video_frame", lambda p: (tmp_path / "f.jpg").read_bytes())
    assert Image.open(io.BytesIO(thumbs.render("clip.mp4", 100, False))).size == (100, 75)


def test_an_old_version_of_a_path_gives_nothing(client, db):
    a = ids(client)["a_90.png"]
    db.execute("UPDATE files SET current=0 WHERE id=?", (a["id"],))
    db.commit()
    assert client.get(f"/api/files/{a['id']}").status_code == 404
    assert client.get(a["thumb"]).status_code == 404  # not made: the row an old link names is no longer current


def test_a_cache_folder_changed_while_running_is_used_at_once(client, tmp_path, monkeypatch):
    a = ids(client)["b_05.png"]
    monkeypatch.setenv("FILECAT_THUMB_CACHE", str(tmp_path / "moved"))
    assert client.get(a["thumb"]).status_code == 200 and (tmp_path / "moved" / a["thumb"].split("/", 4)[4]).is_file()


def test_pillow_is_warmed_before_the_first_request(monkeypatch):
    # Pillow's lazy plugin load is not thread-safe, so the server loads the formats at start-up (thumbs.warm).
    from PIL import Image

    called = []
    monkeypatch.setattr(Image, "init", lambda: called.append("init"))
    thumbs.warm()
    assert called == ["init"]


def test_the_engine_is_opened_once_however_many_first_requests_arrive_at_once(monkeypatch):
    # Opening migrates the catalogue through Alembic's process-wide state: two at once failed with a KeyError (a 404 on thumbnails).
    from concurrent.futures import ThreadPoolExecutor

    from filecat.server.app import Catalogue

    calls = []
    monkeypatch.setattr(server, "open_engine", lambda: calls.append(1) or object())
    cat = Catalogue()
    with ThreadPoolExecutor(8) as ex:
        engines = list(ex.map(lambda _: cat.engine(), range(16)))
    assert len(calls) == 1 and len({id(e) for e in engines}) == 1


def test_the_web_apps_schema_file_matches_the_server():
    # web/openapi.json is what the web app's types are generated from: a route or model change must update it
    # (`filecat openapi`), as CI's `filecat openapi --check` also demands.
    import os

    from strata_python import web

    path = os.path.join(os.path.dirname(__file__), "..", "..", "web", "openapi.json")
    with open(path, encoding="utf-8") as f:  # universal newlines: a Windows checkout may have CRLF
        assert f.read() == web.openapi_text(server.create_app())


def test_serving_warms_pillow_and_schema_generation_does_not(monkeypatch):
    # `filecat openapi` builds the app without Pillow being importable; only a server that will serve thumbnails warms it.
    warmed = []
    monkeypatch.setattr(thumbs, "warm", lambda: warmed.append(1))
    server.create_app()
    assert warmed == []
    monkeypatch.setattr(server.web, "serve", lambda *a, **k: None)
    server.main([])
    assert warmed == [1]


def test_look_alikes_and_duplicates_over_http(client, db):
    # the fixture has three different pictures and a text file: nothing is a look-alike or a duplicate yet
    a = ids(client)["a_90.png"]["id"]
    assert client.get(f"/api/files/{a}/similar").json() == []
    assert client.get("/api/files/9999/similar").status_code == 404
    assert client.get(f"/api/files/{a}/similar", params={"distance": 99}).status_code == 422
    page = client.get("/api/duplicates").json()
    assert page == {"items": [], "next": None, "total": None}
    assert client.get("/api/duplicates", params={"after": "zz"}).status_code == 400


def test_duplicates_list_each_set_with_its_files(db, tree, monkeypatch, tmp_path):
    monkeypatch.setenv("FILECAT_HOME", str(tmp_path / "home"))
    big = lambda p: p.write_bytes(b"x" * 4000)
    catalogue(db, tree, {"a1.bin": big, "a2.bin": big, "u.bin": lambda p: p.write_bytes(b"z")})
    core.hash_pending(db, 30)
    (g,) = TestClient(server.create_app()).get("/api/duplicates").json()["items"]
    assert g["copies"] == 2 and g["wasted"] == 4000 and sorted(f["name"] for f in g["files"]) == ["a1.bin", "a2.bin"]
