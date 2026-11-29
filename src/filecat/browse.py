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


def similar(
    c: Conn, file_id: int, max_dist: int = 8, limit: int = 60, model: str = sensitive.DEFAULT_MODEL
) -> list[tuple[Row, int]]:
    """Files whose pHash is within `max_dist` bits of this file's, nearest first, as (row, distance). Files with the very
    same content (same SHA-256) are left out: those are copies, listed by `get_file`'s caller, not look-alikes.

    The database cannot count differing bits, so it finds candidates by banding (as `visual.similar` does): two 64-bit
    hashes within d bits agree exactly on at least one of d+1 bands, so a file is a candidate when any band equals this
    file's. Bit operations on the signed BIGINT work the same on both engines; the exact distance is counted here."""
    own = c.execute(
        "SELECT v.hash,f.sha256 FROM files f JOIN visual_hashes v ON v.file_id=f.id "
        "WHERE f.id=? AND f.current=1 AND v.algo=? AND v.state='ok'",
        (file_id, ALGO),
    ).fetchone()
    if own is None:
        c.commit()
        return []
    h, sha = own[0], own[1]
    if (
        max_dist == 0
    ):  # one band would be 64 bits wide, a mask too big for a signed SQL integer: compare the hash itself
        bands, band_params = "v.hash=?", [h]
    else:
        nb = max_dist + 1
        width = -(-64 // nb)
        mask = (1 << width) - 1
        bands = " OR ".join(f"((v.hash >> {b * width}) & {mask})=?" for b in range(nb))
        band_params = [(h >> (b * width)) & mask for b in range(nb)]
    cand = c.execute(
        f"SELECT f.id,v.hash FROM files f JOIN visual_hashes v ON v.file_id=f.id "
        f"WHERE f.current=1 AND f.state='ok' AND v.algo='{ALGO}' AND v.state='ok' AND f.id<>? AND ({bands})",
        (file_id, *band_params),
    ).fetchall()
    found = sorted(
        ((fid, d) for fid, oh in cand if (d := ((h ^ oh) & 0xFFFFFFFFFFFFFFFF).bit_count()) <= max_dist),
        key=lambda x: (x[1], x[0]),
    )
    out: list[tuple[Row, int]] = []
    for fid, d in found:
        r = get_file(c, fid, model)
        if r is not None and (sha is None or r.sha256 != bytes(sha).hex()):
            out.append((r, d))
            if len(out) >= limit:
                break
    return out


@dataclass
class DupGroup:
    sha256: str
    size: int
    copies: int
    wasted: int  # bytes that would be freed by keeping one: (copies - 1) * size
    files: list[Row]  # the first few


def duplicates(
    c: Conn,
    collection: str | None = None,
    across: bool = False,
    min_size: int = 0,
    after: str | None = None,
    limit: int = 30,
    model: str = sensitive.DEFAULT_MODEL,
    show: int = 6,
) -> tuple[list[DupGroup], str | None]:
    """Sets of current files with identical content, the most wasted space first; a cursor pages them (keyset on the wasted
    bytes and the hash, so a scan adding files while someone pages does not repeat or skip a group)."""
    where = "current=1 AND state='ok' AND sha256 IS NOT NULL AND size>=?"
    params: list = [min_size]  # pyright: ignore[reportMissingTypeArgument]
    if collection:
        where += " AND collection_id=(SELECT id FROM collections WHERE name=?)"
        params.append(collection)
    having = "COUNT(*)>1" + (" AND COUNT(DISTINCT collection_id)>1" if across else "")
    waste = "(COUNT(*)-1)*MAX(size)"  # not an alias: Postgres allows none in HAVING or ORDER BY expressions
    if after:
        try:
            w, _, sha_hex = after.partition("\t")
            wv, sv = int(w), bytes.fromhex(sha_hex)
        except ValueError:
            raise ValueError(f"bad cursor {after!r}") from None
        having += f" AND ({waste}<? OR ({waste}=? AND sha256>?))"
        params += [wv, wv, sv]
    rows = c.execute(
        f"SELECT sha256,COUNT(*),MAX(size) FROM files WHERE {where} GROUP BY sha256 HAVING {having} "
        f"ORDER BY {waste} DESC, sha256 LIMIT ?",
        (*params, limit + 1),
    ).fetchall()
    groups: list[DupGroup] = []
    for sha, n, size in rows[:limit]:
        # the copies in the same scope as the count: with a collection chosen, that collection's own
        files = c.execute(
            f"SELECT {COLS} {FROM} WHERE f.current=1 AND f.state='ok' AND f.sha256=?"
            + (" AND c.name=?" if collection else "")
            + " ORDER BY c.name, f.root, f.path LIMIT ?",
            (model, bytes(sha), *([collection] if collection else []), show),
        ).fetchall()
        groups.append(DupGroup(bytes(sha).hex(), int(size), int(n), (int(n) - 1) * int(size), [_row(r) for r in files]))
    c.commit()
    nxt = f"{groups[-1].wasted}\t{groups[-1].sha256}" if len(rows) > limit and groups else None
    return groups, nxt
