"""The database: connection and schema. One DB for every collection so identical content can be found across them.

Where: FILECAT_DB, else the first line of ~/.config/filecat/database, else ~/.local/share/filecat/catalog.db. Each is
a SQLite path or a PostgreSQL URL. The file is how every caller agrees without its own environment (the timer, the
Takeout inbox, a shell); a PostgreSQL setup holds e.g. postgresql:///mydb?options=-csearch_path%3Dfilecat (schema filecat
of the shared database).
Schema: SQLAlchemy models (models.py) with Alembic migrations (migrations/), through strata_python.db; pending
migrations are applied on connect. A PostgreSQL catalogue is opened only by a process that says so (STRATA_DB_LIVE=1
in its service unit or launcher; never under tests), and its engine is strata_python.db's bounded one: a few
connections, a 2 min statement timeout and a 2 min limit on a transaction left idle, so no code may hold a transaction
open across slow work (hashing, decoding, a service call): it commits first. A SQLite catalogue from before Alembic (PRAGMA user_version 2, same tables) is adopted by
stamping it at the first revision, so nothing is rewritten.

The code keeps sqlite3-style calls (`c.execute(sql, params)` with `?` placeholders, `with c:` for a transaction,
`c.commit()`): `Conn` turns them into SQLAlchemy text() statements, so one set of queries runs on both engines.
"""

import os
import re
from pathlib import Path

from sqlalchemy import bindparam, inspect, text
from strata_python import db as strata_db
from strata_python.db.config import with_search_path

DB_ENV = "FILECAT_DB"
DB_FILE = "~/.config/filecat/database"
DEFAULT_DB = "~/.local/share/filecat/catalog.db"
SCHEMA = "filecat"  # its schema in the shared Postgres
MIGRATIONS = Path(__file__).resolve().parent / "migrations"
FIRST_REVISION = "0001"  # the original user_version 2 schema


def configured():
    if os.environ.get(DB_ENV):
        return os.environ[DB_ENV]
    f = os.path.expanduser(DB_FILE)
    if os.path.isfile(f):
        with open(f) as fh:
            line = fh.readline().strip()
        if line:
            return line
    return DEFAULT_DB


def db_url():
    v = configured()
    if v.startswith(("postgresql:", "postgres:", "postgresql+psycopg:")):
        return with_search_path(strata_db.normalise_url(v), SCHEMA)
    return "sqlite:///" + os.path.abspath(os.path.expanduser(v))


def db_path():  # for messages; the URL for Postgres
    return db_url().removeprefix("sqlite:///")


_PARAM = re.compile(r"\?")


def _named(sql, params):
    """sqlite3 style (`?`, a tuple) -> SQLAlchemy style (`:p0`, a dict). The queries have no literal '?'."""
    if isinstance(params, dict):
        return sql, params
    params = tuple(params)
    n = iter(range(len(params)))
    return _PARAM.sub(lambda _: f":p{next(n)}", sql), {f"p{i}": v for i, v in enumerate(params)}


class Conn:
    """A sqlite3.Connection look-alike over one SQLAlchemy connection."""

    def __init__(s, engine, shared=False):
        """`shared`: the engine belongs to someone else (the web server keeps one for all its requests), so `close`
        returns this connection to its pool and leaves the engine alone."""
        s.engine = engine
        s.shared = shared
        s.dialect = engine.dialect.name
        s.conn = engine.connect()

    def execute(s, sql, params=()):
        q, p = _named(sql, params)
        return s.conn.execute(text(q), p)

    def execute_ids(s, sql, ids, **params):
        """`sql` with `:ids` expanded to a list (UPDATE ... WHERE id IN :ids), in chunks."""
        st = text(sql).bindparams(bindparam("ids", expanding=True))
        n = 0
        ids = list(ids)
        for i in range(0, len(ids), 5000):
            n += s.conn.execute(st, {"ids": ids[i : i + 5000], **params}).rowcount
        return n

    def commit(s):
        s.conn.commit()

    def rollback(s):
        s.conn.rollback()

    def close(s):
        s.conn.close()
        if not s.shared:
            s.engine.dispose()

    def __enter__(s):
        return s

    def __exit__(s, exc, *_):
        if exc is None:
            s.conn.commit()
        else:
            s.conn.rollback()

    # The few expressions that differ between the engines
    def hex6(s, col):
        """First 6 bytes of a BLOB as upper-case hex (a short, readable hash prefix)."""
        return (
            f"upper(encode(substring({col} from 1 for 6), 'hex'))"
            if s.dialect == "postgresql"
            else f"hex(substr({col},1,6))"
        )

    def as_text(s, col):
        """Any column as comparable text (COALESCE over columns of different types needs one type). NULL stays NULL,
        so COALESCE can fall through to the next column: SQLite's hex(NULL) is '' (not NULL), hence the CASE."""
        if col != "sha256":
            return f"CAST({col} AS TEXT)"
        if s.dialect == "postgresql":
            return f"upper(encode({col}, 'hex'))"
        return f"CASE WHEN {col} IS NULL THEN NULL ELSE hex({col}) END"


def _adopt_pre_alembic(engine):
    """An existing SQLite catalogue made by the old hand-written schema (PRAGMA user_version 2): same tables, so mark
    it as being at the first revision instead of creating them again."""
    if engine.dialect.name != "sqlite":
        return
    names = inspect(engine).get_table_names()
    if "files" in names and "alembic_version" not in names:
        from alembic import command
        from strata_python.db.migrations import make_config

        from .models import Base

        with engine.begin() as conn:
            command.stamp(make_config(MIGRATIONS, Base.metadata, conn), FIRST_REVISION)


def connect(path=None):
    """The catalogue, migrated to the newest schema. `path` (tests): a SQLite path or a URL."""
    return Conn(open_engine(path))


def open_engine(path=None):
    """The catalogue's engine, migrated to the newest schema: one for a whole process that serves many requests (the web
    app). Migrating changes Alembic's process-wide state, so it must happen once, never in concurrent requests."""
    from .models import Base

    url = db_url() if path is None else (path if "://" in path else "sqlite:///" + os.path.abspath(path))
    if url.startswith("sqlite:///"):
        os.makedirs(os.path.dirname(url.removeprefix("sqlite:///")) or ".", exist_ok=True)
    # one connection in use at a time (Conn holds it); strata_python.db bounds the pool and sets the server timeouts
    engine = strata_db.connect(url)
    if engine.dialect.name == "sqlite":
        from sqlalchemy import event

        @event.listens_for(engine, "connect")
        def _sqlite(dbapi_conn, _):  # as before: WAL, a long busy timeout, cheap fsyncs
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.execute("PRAGMA busy_timeout=120000")
            cur.close()

    _adopt_pre_alembic(engine)
    strata_db.upgrade(engine, MIGRATIONS, Base.metadata, owner_role=SCHEMA, schema=SCHEMA)
    return engine
