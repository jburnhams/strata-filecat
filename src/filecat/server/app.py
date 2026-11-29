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
    GET /api/files/{id}/thumb?size=&reveal=   JPEG thumbnail or preview; blurred when sensitive unless reveal=true

The catalogue is opened as everywhere in filecat (FILECAT_DB, ~/.config/filecat/database, the SQLite default). The server
never writes to it and never serves a path outside a collection's root. It has no login: it listens on 127.0.0.1 unless
told otherwise, and shows pictures that may be sensitive, so put it behind your own access control if you expose it.
"""

import os
import threading
from collections.abc import Iterator, Sequence
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy.engine import Engine
from strata_python import web
from strata_python.contracts import ApiModel, Page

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


def item(r: browse.Row, threshold: float) -> FileItem:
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
        blurred=r.sensitive is not None and r.sensitive >= threshold,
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
        return Page[FileItem](items=[item(r, threshold()) for r in rows], next=nxt, total=total)

    @app.get("/api/files/{file_id}")
    def get_file(file_id: int, db: Db) -> FileDetail:
        model = SETTINGS.get("sensitive_model")
        r = browse.get_file(db, file_id, model)
        if r is None:
            raise KeyError(f"no file {file_id}")
        same = [x for x in browse.copies(db, r.sha256, model) if x.id != r.id] if r.sha256 else []
        t = threshold()
        return FileDetail(file=item(r, t), copies=[item(x, t) for x in same])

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
            SimilarItem(file=item(r, t), distance=d) for r, d in browse.similar(db, file_id, distance, limit, model)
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
                    sha256=g.sha256, size=g.size, copies=g.copies, wasted=g.wasted, files=[item(f, t) for f in g.files]
                )
                for g in groups
            ],
            next=nxt,
        )

    @app.get("/api/files/{file_id}/thumb", response_class=Response)
    def get_thumb(
        file_id: int,
        db: Db,
        size: Literal["small", "large"] = "small",
        reveal: bool = False,
        if_none_match: Annotated[str | None, Header()] = None,
    ) -> Response:
        r = browse.get_file(db, file_id, SETTINGS.get("sensitive_model"))
        if r is None:
            raise KeyError(f"no file {file_id}")
        full = browse.disk_path(db, r)
        if full is None:
            raise HTTPException(404, "the file is not on this machine")
        blur = r.sensitive is not None and r.sensitive >= threshold() and not reveal
        # The score, the threshold and the model can change while the row stays the same, so a browser must ask again
        # each time (no-cache); the ETag names the variant actually served, so an unchanged one is a cheap 304 and a
        # file that has since become sensitive is never shown from the browser's copy.
        etag = f'"{r.id}-{size}-{"b" if blur else "r"}"'
        headers = {"Cache-Control": "private, no-cache", "ETag": etag}
        if if_none_match == etag:
            return Response(status_code=304, headers=headers)
        try:
            data = thumbs.cached(SETTINGS.get("thumb_cache"), r.id, full, size, blur)
        except thumbs.NoThumbnail as e:
            raise HTTPException(404, str(e)) from e
        return Response(data, media_type="image/jpeg", headers=headers)

    web.add_web(app, STATIC, LANDING)  # last: its catch-all serves the web app at every other path
    return app


def main(argv: Sequence[str] | None = None) -> None:
    thumbs.warm()  # Pillow's formats load once, before the first request's threads (see thumbs.warm)
    web.serve(create_app(), argv, default_port=8372, banner="filecat web app (read-only)")
