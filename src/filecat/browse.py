"""Read-only queries behind the web app: collections, a filtered and paged list of files, one file with its copies.

Files listed are the current, readable versions (`current=1 AND state='ok'`). The sensitive score and the pHash are
LEFT JOINed, so a file without them is still listed. Paging uses a cursor (an opaque string), not an offset, so rows
added by a scan while someone pages do not repeat or vanish. SQL stays portable (see AGENTS.md): `?` placeholders, no
dialect functions; the SHA-256 is turned into hex in Python.
"""

from dataclasses import dataclass

from . import sensitive
from .db import Conn
from .thumbs import kind_of
from .visual import ALGO, EXTS

KINDS = ("image", "video", "other")
SORTS = ("id", "path", "size", "sensitive")


@dataclass
class Filters:
    collection: str | None = None
    root: str | None = None
    q: str | None = None  # substring of the path, case-insensitive
    kind: str | None = None  # one of KINDS
    min_sensitive: float | None = None
    max_sensitive: float | None = None
    scored: bool | None = None  # True: only files with a sensitive score, False: only files without
    sort: str = "id"
    model: str = sensitive.DEFAULT_MODEL


@dataclass
class Row:
    id: int
    collection: str
    root: str
    path: str
    size: int
    sha256: str | None
    mtime: int | None
    kind: str
    sensitive: float | None
    frames: int | None
    phash: int | None
    width: int | None
    height: int | None


COLS = "f.id,c.name,f.root,f.path,f.size,f.sha256,f.mtime,s.score,s.frames,v.hash,v.width,v.height"
FROM = (
    "FROM files f JOIN collections c ON c.id=f.collection_id "
    "LEFT JOIN sensitive_scores s ON s.file_id=f.id AND s.model=? AND s.state='ok' "
    f"LEFT JOIN visual_hashes v ON v.file_id=f.id AND v.algo='{ALGO}' AND v.state='ok' "
)


def _like(text: str) -> str:
    """A LIKE pattern for a substring, with the wildcard characters in the text taken literally."""
    esc = text.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{esc}%"


def _ext_clause(exts: tuple[str, ...]) -> str:
    return " OR ".join(f"LOWER(f.path) LIKE '%{e}'" for e in exts)


def _row(r: tuple) -> Row:  # pyright: ignore[reportMissingTypeArgument]
    sha = bytes(r[5]).hex() if r[5] is not None else None
    return Row(r[0], r[1], r[2], r[3], r[4], sha, r[6], kind_of(r[3]), r[7], r[8], r[9], r[10], r[11])


def where(fl: Filters) -> tuple[str, list]:  # pyright: ignore[reportMissingTypeArgument]
    """The WHERE clause (starting `WHERE`) and its parameters, in order, after the model parameter of FROM."""
    w = ["f.current=1", "f.state='ok'"]
    p: list = []  # pyright: ignore[reportMissingTypeArgument]
    if fl.collection:
        w.append("c.name=?")
        p.append(fl.collection)
    if fl.root:
        w.append("f.root=?")
        p.append(fl.root)
    if fl.q:
        w.append("LOWER(f.path) LIKE ? ESCAPE '\\'")
        p.append(_like(fl.q))
    if fl.kind == "image":
        w.append(f"({_ext_clause(EXTS)})")
    elif fl.kind == "video":
        w.append(f"({_ext_clause(sensitive.VIDEO_EXTS)})")
    elif fl.kind == "other":
        w.append(f"NOT ({_ext_clause(EXTS + sensitive.VIDEO_EXTS)})")
    if fl.min_sensitive is not None:
        w.append("s.score>=?")
        p.append(fl.min_sensitive)
    if fl.max_sensitive is not None:
        w.append("s.score<=?")
        p.append(fl.max_sensitive)
    if fl.scored is True or fl.sort == "sensitive":
        w.append("s.score IS NOT NULL")
    elif fl.scored is False:
        w.append("s.score IS NULL")
    return "WHERE " + " AND ".join(w), p


def _cursor(sort: str, r: Row) -> str:
    return {
        "id": str(r.id),
        "path": f"{r.path}\t{r.id}",
        "size": f"{r.size}\t{r.id}",
        "sensitive": f"{r.sensitive}\t{r.id}",
    }[sort]


def _after(sort: str, cur: str) -> tuple[str, list]:  # pyright: ignore[reportMissingTypeArgument]
    """Keyset condition for the rows after the cursor. `id` ascending; `path` ascending; `size` and `sensitive`
    descending (biggest and most sensitive first), with the id as the tie-break so no row is skipped or repeated."""
    try:
        if sort == "id":
            return "f.id>?", [int(cur)]
        a, _, b = cur.rpartition("\t")
        i = int(b)
        if sort == "path":
            return "(f.path>? OR (f.path=? AND f.id>?))", [a, a, i]
        v = float(a) if sort == "sensitive" else int(a)
        col = "s.score" if sort == "sensitive" else "f.size"
        return f"({col}<? OR ({col}=? AND f.id>?))", [v, v, i]
    except ValueError:
        raise ValueError(f"bad cursor {cur!r}") from None


def list_files(c: Conn, fl: Filters, after: str | None = None, limit: int = 50) -> tuple[list[Row], str | None]:
    if fl.sort not in SORTS:
        raise ValueError(f"sort is one of {', '.join(SORTS)}")
    if fl.kind is not None and fl.kind not in KINDS:
        raise ValueError(f"kind is one of {', '.join(KINDS)}")
    clause, params = where(fl)
    if after:
        extra, ep = _after(fl.sort, after)
        clause += f" AND {extra}"
        params += ep
    # size and sensitive run biggest first; the id tie-break always ascends
    order = {"id": "f.id", "path": "f.path, f.id", "size": "f.size DESC, f.id", "sensitive": "s.score DESC, f.id"}[
        fl.sort
    ]
    rows = c.execute(
        f"SELECT {COLS} {FROM} {clause} ORDER BY {order} LIMIT ?", (fl.model, *params, limit + 1)
    ).fetchall()
    c.commit()
    out = [_row(r) for r in rows[:limit]]
    return out, (_cursor(fl.sort, out[-1]) if len(rows) > limit and out else None)


def count_files(c: Conn, fl: Filters) -> int:
    clause, params = where(fl)
    n = c.execute(f"SELECT COUNT(*) {FROM} {clause}", (fl.model, *params)).fetchone()[0]
    c.commit()
    return int(n)


def get_file(c: Conn, file_id: int, model: str = sensitive.DEFAULT_MODEL) -> Row | None:
    # only the current, readable version: an old row's id must never render the file that replaced it
    r = c.execute(f"SELECT {COLS} {FROM} WHERE f.id=? AND f.current=1 AND f.state='ok'", (model, file_id)).fetchone()
    c.commit()
    return _row(r) if r else None


def copies(c: Conn, sha256_hex: str, model: str = sensitive.DEFAULT_MODEL) -> list[Row]:
    """Every current file with this exact content (same SHA-256), in any collection."""
    rows = c.execute(
        f"SELECT {COLS} {FROM} WHERE f.current=1 AND f.sha256=? ORDER BY c.name, f.root, f.path LIMIT 200",
        (model, bytes.fromhex(sha256_hex)),
    ).fetchall()
    c.commit()
    return [_row(r) for r in rows]


def collections(c: Conn, model: str = sensitive.DEFAULT_MODEL) -> list[dict[str, object]]:
    """Each collection with its roots and counts: current files, images, scored files."""
    out: list[dict[str, object]] = []
    for cid, name, profile, note in c.execute("SELECT id,name,profile,note FROM collections ORDER BY name").fetchall():
        files, size = c.execute(
            "SELECT COUNT(*),COALESCE(SUM(size),0) FROM files WHERE collection_id=? AND current=1 AND state='ok'",
            (cid,),
        ).fetchone()
        scored = c.execute(
            "SELECT COUNT(*) FROM files f JOIN sensitive_scores s ON s.file_id=f.id AND s.model=? AND s.state='ok' "
            "WHERE f.collection_id=? AND f.current=1",
            (model, cid),
        ).fetchone()[0]
        roots = [
            r[0] for r in c.execute("SELECT label FROM roots WHERE collection_id=? ORDER BY label", (cid,)).fetchall()
        ]
        out.append(
            dict(
                name=name,
                profile=profile,
                note=note,
                roots=roots,
                files=int(files),
                bytes=int(size),
                scored=int(scored),
            )
        )
    c.commit()
    return out


def disk_path(c: Conn, row: Row) -> str | None:
    """Where the file is on disk: its root's folder plus its path, or None when that would leave the root (a path with
    `..`, a link out of it) or the root is not on this machine. Everything the app serves goes through this."""
    import os

    r = c.execute(
        "SELECT r.path FROM roots r JOIN collections c ON c.id=r.collection_id WHERE c.name=? AND r.label=?",
        (row.collection, row.root),
    ).fetchone()
    c.commit()
    if not r:
        return None
    base = os.path.realpath(r[0])
    full = os.path.realpath(os.path.join(base, row.path))
    return full if os.path.commonpath([base, full]) == base and os.path.isfile(full) else None
