"""The web server: `filecat serve [--host 127.0.0.1] [--port 8372]` (read-only).

From strata-python: GET /api/health, GET and PUT /api/settings, GET /api/system, /api/docs, /api/openapi.json and the web
app's pages. Routes of this app:

    GET /api/collections                      each collection with its roots and counts
    GET /api/files?collection=&root=&q=&kind=&min_sensitive=&max_sensitive=&scored=&sort=&after=&limit=
                                              one page of files (items, next cursor, total on the first page)
    GET /api/files/{id}                       one file and every other current file with the same content
    GET /api/files/{id}/similar?distance=     files whose pHash is within that many bits (default 8), nearest first
    GET /api/duplicates?collection=&across=&min_size=&after=&limit=
                                              sets of identical files, most wasted space first (a Page)
    GET /api/thumbs/<signature>/<path>         a thumbnail or preview, by the signed link a file item carries

Pictures are served without the database: a page of thumbnails once held a connection per picture, and on the shared
PostgreSQL that is how an app runs the server out of connections. So the answer that lists files (which read the
database anyway) carries a signed link per picture it may show (strata_python.links): `thumb` and `preview` as the page
shows them (blurred when the score is at or above the threshold), and `thumb_revealed` / `preview_revealed` for a blurred
one, only when it is blurred. The link names the cache file (row id, size, blurred or not), so the route checks the
signature and reads the disk; only a picture not yet in the cache is made, and that one asks the database where the file
is, once (`fill`). A row id names its bytes for good (a changed file is a new row), so a link is cached for a year.

The catalogue is opened as everywhere in filecat (FILECAT_DB, ~/.config/filecat/database, the SQLite default). The server
never writes to it and never serves a path outside a collection's root. It has no login: it listens on 127.0.0.1 unless
told otherwise, and shows pictures that may be sensitive, so put it behind your own access control if you expose it.
"""

import contextlib
import os
import threading
from collections.abc import Iterator, Sequence
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Query, Request
from pydantic import BaseModel
from sqlalchemy.engine import Engine
from strata_python import web
from strata_python.contracts import ApiModel, Page
from strata_python.links import Links

from filecat import __version__, browse, thumbs
from filecat.appsettings import SETTINGS
from filecat.db import Conn, open_engine

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
LANDING = os.path.join(HERE, "landing.html")
COMMIT = web.source_commit(__file__)  # None when installed from a wheel


class FileItem(ApiModel):
    id: int
    collection: str
    root: str
    path: str
    name: str
    size: int
    sha256: str | None = None
    mtime: int | None = None
    kind: Literal["image", "video", "other"]
    sensitive: float | None = None  # 0-1, None when not scored; a video's is its highest sampled frame
    blurred: bool  # True when the thumbnail is blurred unless revealed (score at or above the threshold)
    thumb: str | None = None  # signed links to the pictures as the page shows them; None for a file with no picture
    preview: str | None = None
    thumb_revealed: str | None = None  # the same unblurred, only when blurred
    preview_revealed: str | None = None
    frames: int | None = None
    phash: str | None = None  # 64-bit pHash as 16 hex digits
    width: int | None = None
    height: int | None = None


class FileDetail(ApiModel):
    file: FileItem
    copies: list[FileItem]  # other current files with the same SHA-256, in any collection


class SimilarItem(ApiModel):
    file: FileItem
    distance: int  # differing bits of 64; 0 is the same picture by pHash, the usual "same picture" line is 6


class DuplicateGroup(ApiModel):
    sha256: str
    size: int
    copies: int
    wasted: int  # bytes freed by keeping one copy: (copies - 1) * size
    files: list[FileItem]  # the first few copies


class CollectionInfo(ApiModel):
    name: str
    profile: str
    note: str | None = None
    roots: list[str]
    files: int
    bytes: int
    scored: int


THUMBS = "/api/thumbs"


class ThumbLinks(Links):
    """Links to files in the thumbnail cache, whose folder is a setting that can change while the server runs: the folder
    is read at each use, and the key lives in the app's home, so a new cache folder keeps the links valid."""

    def __init__(self) -> None:
        super().__init__(".", prefix=THUMBS, key_file=os.path.join(SETTINGS.home(), "links.key"))

    @property
    def root(self) -> str:  # pyright: ignore[reportIncompatibleVariableOverride]
        return SETTINGS.get("thumb_cache")

    @root.setter
    def root(self, _value: str) -> None:  # Links.__init__ sets it; the setting is the folder
        pass


def thumb_links(links: Links, r: browse.Row, blurred: bool) -> dict[str, str | None]:
    if r.kind == "other":
        return {}

    def url(size: str, blur: bool) -> str:
        return links.url(thumbs.cache_path(r.id, size, blur))

    out: dict[str, str | None] = {"thumb": url("small", blurred), "preview": url("large", blurred)}
    if blurred:
        out |= {"thumb_revealed": url("small", False), "preview_revealed": url("large", False)}
    return out


def item(r: browse.Row, threshold: float, links: Links) -> FileItem:
    blurred = r.sensitive is not None and r.sensitive >= threshold
    return FileItem(
        id=r.id,
        collection=r.collection,
        root=r.root,
        path=r.path,
        name=r.path.rsplit("/", 1)[-1],
        size=r.size,
        sha256=r.sha256,
        mtime=r.mtime,
        kind=r.kind,  # pyright: ignore[reportArgumentType]
        sensitive=r.sensitive,
        blurred=blurred,
        **thumb_links(links, r, blurred),
        frames=r.frames,
        phash=f"{r.phash & 0xFFFFFFFFFFFFFFFF:016x}" if r.phash is not None else None,
        width=r.width,
        height=r.height,
    )


class Catalogue:
    """The catalogue's engine for one app: opened and migrated once, on the first request that needs it (so `filecat
    openapi` and a server nobody asks anything of never touch the database). Requests run in threads and a migration is
    not thread-safe, so concurrent first requests wait for one opening; each request then takes a connection from the pool."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._engine: Engine | None = None

    def engine(self) -> Engine:
        with self._lock:
            if self._engine is None:
                self._engine = open_engine()
            return self._engine

    def conn(self) -> Iterator[Conn]:
        c = Conn(self.engine(), shared=True)  # closing it returns the connection to the pool, not the engine
        try:
            yield c
        finally:
            c.close()


def catalogue(request: Request) -> Iterator[Conn]:
    yield from request.app.state.catalogue.conn()  # one per app (set in create_app), so apps with their own catalogues stay apart


Db = Annotated[Conn, Depends(catalogue)]


class FileQuery(BaseModel):
    collection: str | None = None
    root: str | None = None
    q: str | None = None
    kind: Literal["image", "video", "other"] | None = None
    min_sensitive: float | None = None
    max_sensitive: float | None = None
    scored: bool | None = None
    sort: Literal["id", "path", "size", "sensitive"] = "id"


def create_app() -> FastAPI:
    app = web.base_app("filecat", __version__, SETTINGS, commit=COMMIT)
    app.state.catalogue = Catalogue()
    links = ThumbLinks()
    web.add_error_handlers(app)  # a ValueError is a 400 answer, a KeyError a 404
    web.add_system(
        app,
        __version__,
        commit=COMMIT,
        folders={"home": SETTINGS.home, "thumbnails": lambda: SETTINGS.get("thumb_cache")},
    )

    def threshold() -> float:
        return SETTINGS.get_float("sensitive_threshold")

    def filters(q: FileQuery) -> browse.Filters:
        return browse.Filters(**q.model_dump(), model=SETTINGS.get("sensitive_model"))

    @app.get("/api/collections")
    def get_collections(db: Db) -> list[CollectionInfo]:
        return [CollectionInfo(**c) for c in browse.collections(db, SETTINGS.get("sensitive_model"))]  # pyright: ignore[reportArgumentType]

    @app.get("/api/files")
    def get_files(
        db: Db,
        q: Annotated[FileQuery, Query()],
        after: str | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> Page[FileItem]:
        fl = filters(q)
        rows, nxt = browse.list_files(db, fl, after, limit)
        total = None if after else browse.count_files(db, fl)
        return Page[FileItem](items=[item(r, threshold(), links) for r in rows], next=nxt, total=total)

    @app.get("/api/files/{file_id}")
    def get_file(file_id: int, db: Db) -> FileDetail:
        model = SETTINGS.get("sensitive_model")
        r = browse.get_file(db, file_id, model)
        if r is None:
            raise KeyError(f"no file {file_id}")
        same = [x for x in browse.copies(db, r.sha256, model) if x.id != r.id] if r.sha256 else []
        t = threshold()
        return FileDetail(file=item(r, t, links), copies=[item(x, t, links) for x in same])

    @app.get("/api/files/{file_id}/similar")
    def get_similar(
        file_id: int,
        db: Db,
        distance: Annotated[int, Query(ge=0, le=16)] = 8,
        limit: Annotated[int, Query(ge=1, le=200)] = 60,
    ) -> list[SimilarItem]:
        model = SETTINGS.get("sensitive_model")
        if browse.get_file(db, file_id, model) is None:
            raise KeyError(f"no file {file_id}")
        t = threshold()
        return [
            SimilarItem(file=item(r, t, links), distance=d)
            for r, d in browse.similar(db, file_id, distance, limit, model)
        ]

    @app.get("/api/duplicates")
    def get_duplicates(
        db: Db,
        collection: str | None = None,
        across: bool = False,
        min_size: Annotated[int, Query(ge=0)] = 0,
        after: str | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 30,
    ) -> Page[DuplicateGroup]:
        t = threshold()
        groups, nxt = browse.duplicates(db, collection, across, min_size, after, limit, SETTINGS.get("sensitive_model"))
        return Page[DuplicateGroup](
            items=[
                DuplicateGroup(
                    sha256=g.sha256,
                    size=g.size,
                    copies=g.copies,
                    wasted=g.wasted,
                    files=[item(f, t, links) for f in g.files],
                )
                for g in groups
            ],
            next=nxt,
        )

    def fill(path: str) -> bytes | None:
        """A picture the cache does not have yet: the only file request that asks the database (where the file is)."""
        want = thumbs.parse_cache_path(path)
        if want is None:
            return None
        file_id, size, blur = want
        with contextlib.closing(Conn(app.state.catalogue.engine(), shared=True)) as c:
            r = browse.get_file(c, file_id, SETTINGS.get("sensitive_model"))
            full = browse.disk_path(c, r) if r is not None else None  # each commits: no transaction while it renders
        if full is None:
            return None
        try:
            return thumbs.render(full, thumbs.SIZES[size], blur)
        except thumbs.NoThumbnail:
            return None

    web.add_files(app, links, fill=fill)  # before add_web, whose catch-all would answer first

    web.add_web(app, STATIC, LANDING)  # last: its catch-all serves the web app at every other path
    return app


def main(argv: Sequence[str] | None = None) -> None:
    thumbs.warm()  # Pillow's formats load once, before the first request's threads (see thumbs.warm)
    web.serve(create_app(), argv, default_port=8372, banner="filecat web app (read-only)")
