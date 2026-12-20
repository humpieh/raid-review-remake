"""State that must outlive a server instance (a hosted deployment).

The desktop app keeps its state in its data folder: guilds.json, one SQLite file per guild, the Warcraft
Logs sign-in and response cache, Raidbots' data files. A hosted deployment has several server instances and
no lasting local disk, so the same state lives in its PostgreSQL database instead, in the database's own
schema:

    app_guilds      the tracked guilds (instead of guilds.json)
    app_settings    small values by name: the Warcraft Logs sign-in token
    app_wcl_cache   Warcraft Logs responses, kept per guild, so no guild ever reads another's
    app_files       Raidbots' talent and bonus data
    app_jobs        the import queue: the logs waiting to be imported and how each went
                    (app/services/import_queue.py)

Each guild's own tables live in a schema of their own (app/database.py, app/db_setup.py).

The hosted database is reached through a pooler that hands its server connections on to other connections
between transactions, so nothing relies on what a session keeps: the storage tables are named with their
schema (STORAGE_SCHEMA), and a lock or a search_path, where one is needed at all, lasts one transaction
(advisory_lock here, app/database.py, migrations/env.py).

Nothing here connects anywhere until a database is configured (use_database). The desktop app and the unit
tests run without one; a hosted deployment configures it from DATABASE_URL at import.
"""
import hashlib
import json
import logging
import re
import time
import zlib
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Identity,
    Integer,
    LargeBinary,
    MetaData,
    PrimaryKeyConstraint,
    String,
    Table,
    Text,
    UniqueConstraint,
    create_engine,
    delete,
    func,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import insert   # insert ... on conflict: this storage is PostgreSQL only
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool, QueuePool

from app.config import settings

logger = logging.getLogger(__name__)

# Guild ids become schema names, so only these characters are ever accepted in one.
GUILD_ID = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
SCHEMA_PREFIX = "guild_"
# PostgreSQL names are at most 63 characters. A guild's longest table or index name takes about 30, so an id
# up to this length becomes a readable schema name and a longer one a hashed one (schema_for).
READABLE_ID = 63 - 30 - len(SCHEMA_PREFIX)

# The storage's own schema. SQLAlchemy puts it in front of every storage table's name, so it makes no
# difference where a connection's search_path points, perhaps after the pooler handed it a server connection
# that another transaction left inside a guild's schema.
STORAGE_SCHEMA = "public"

metadata = MetaData(schema=STORAGE_SCHEMA)

guilds_table = Table(
    "app_guilds",
    metadata,
    Column("id", String(100), primary_key=True),
    Column("seq", Integer, nullable=False),          # the dropdown's order: oldest tracked first
    Column("name", String(100), nullable=False),
    Column("server", String(100), nullable=False, default=""),
    Column("server_slug", String(100), nullable=False, default=""),
    Column("region", String(10), nullable=False, default=""),
    Column("wcl_id", BigInteger),
    Column("label", String(100), nullable=False, default=""),
    Column("auto_import", Boolean, nullable=False, default=False),
    Column("zone_id", Integer),
)

settings_table = Table(
    "app_settings",
    metadata,
    Column("key", String(100), primary_key=True),
    Column("value", Text, nullable=False),           # JSON
)

cache_table = Table(
    "app_wcl_cache",
    metadata,
    Column("guild_id", String(100), nullable=False),
    Column("key", String(255), nullable=False),      # the Warcraft Logs query's cache key
    Column("report_code", String(50), nullable=False),
    Column("body", LargeBinary, nullable=False),     # zlib-compressed JSON
    PrimaryKeyConstraint("guild_id", "key"),
)

reports_table = Table(
    "app_wcl_reports",
    metadata,
    Column("guild_id", String(100), nullable=False),
    Column("report_code", String(50), nullable=False),
    Column("end_time", BigInteger, nullable=False),
    PrimaryKeyConstraint("guild_id", "report_code"),
)

files_table = Table(
    "app_files",
    metadata,
    Column("name", String(100), primary_key=True),
    Column("body", Text, nullable=False),
    Column("fetched_at", DateTime(timezone=True), nullable=False),
)

# One job per guild and log. A job taken by a server is "running" from started_at until it reports back; a
# serverless instance can be cut off before that, which is why the taker's right to the job runs out with
# time (HostedImportQueue.LEASE_S) and attempts are counted.
jobs_table = Table(
    "app_jobs",
    metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("guild_id", String(100), nullable=False),
    Column("code", String(50), nullable=False),          # the Warcraft Logs report
    Column("title", String(255), nullable=False, default=""),
    Column("force", Boolean, nullable=False, default=False),
    Column("update", Boolean, nullable=False, default=False),   # only the pulls added since it was imported
    Column("live", Boolean, nullable=False, default=False),     # queued by live mode
    Column("quiet_empty", Boolean, nullable=False, default=False),
    Column("new_pulls", Integer, nullable=False, default=0),
    Column("status", String(16), nullable=False, default="queued"),   # queued | running | done | failed
    Column("message", Text, nullable=False, default=""),
    Column("attempts", Integer, nullable=False, default=0),
    Column("queued_at", DateTime(timezone=True), nullable=False),    # the queue's order: a job asked for
    Column("started_at", DateTime(timezone=True)),                   # again goes last
    Column("finished_at", DateTime(timezone=True)),
    UniqueConstraint("guild_id", "code", name="app_jobs_one_per_guild_and_log"),
)

# The guild fields kept in app_guilds (Guild in app/guilds.py; db_file is a desktop-only detail).
GUILD_FIELDS = ("id", "name", "server", "server_slug", "region", "wcl_id", "label", "auto_import", "zone_id")
_NOT_NULL_TEXT = ("server", "server_slug", "region", "label")

engine: Optional[Engine] = None
_tables_created = False
# The schemas this process made guild engines for, to find a session's guild from its engine.
_guild_by_schema: dict[str, str] = {}

# The hosted address is a transaction-mode pooler (no prepared statements), and every connection is TLS.
CONNECT_ARGS = {"connect_timeout": 10, "prepare_threshold": None}
# How long to wait for another server to let go of a lock (a migration, a token refresh).
LOCK_WAIT_S = 60.0


def _postgres_url(url: str) -> str:
    """SQLAlchemy with the psycopg 3 driver, however the host spelled the address."""
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def use_database(url: Optional[str]) -> None:
    """Configure the storage (a hosted database's address), or switch it off with None. A hosted deployment
    calls it once, at import; tests point it at a throwaway database."""
    global engine, _tables_created, _guild_by_schema
    old = engine
    engine = (create_engine(_postgres_url(url), poolclass=QueuePool, pool_size=2, max_overflow=4,
                            pool_pre_ping=True, pool_recycle=900, connect_args=CONNECT_ARGS) if url else None)
    _tables_created = False
    _guild_by_schema = {}
    if old is not None:
        old.dispose()


def hosted() -> bool:
    """Is state kept in a hosted database?"""
    return engine is not None


def session() -> Session:
    """A session on the hosted database's own schema."""
    if engine is None:
        raise RuntimeError("No hosted database is configured (app/store.py).")
    return Session(engine)


def migration_engine() -> Engine:
    """A connection of its own for migrating a guild's schema (migrations/env.py): not pooled, so nothing a
    migration sets (the schema it stands in) outlives it."""
    if engine is None:
        raise RuntimeError("No hosted database is configured (app/store.py).")
    return create_engine(engine.url, poolclass=NullPool, connect_args=CONNECT_ARGS)


def create_all() -> None:
    """The storage tables, once per server instance (idempotent)."""
    global _tables_created
    if engine is None or _tables_created:
        return
    for attempt in (1, 2):
        try:
            metadata.create_all(engine)
            _tables_created = True
            return
        except ProgrammingError:      # another instance created the same table at the same moment
            if attempt == 2:
                raise
            time.sleep(1.0)


# --- Guild schemas ---------------------------------------------------------------------------------------------

def schema_for(guild_id: str) -> str:
    """The PostgreSQL schema holding a guild's tables. A guild id is a slug ([a-z0-9-], app/guilds.py);
    anything else is refused here, because the name ends up in SQL (app/db_setup.py)."""
    if not GUILD_ID.fullmatch(guild_id or ""):
        raise ValueError(f"Not a usable guild id: {guild_id!r}")
    if len(guild_id) <= READABLE_ID:
        schema = SCHEMA_PREFIX + guild_id.replace("-", "_")
    else:
        schema = SCHEMA_PREFIX + hashlib.blake2b(guild_id.encode("utf-8"), digest_size=12).hexdigest()
    _guild_by_schema[schema] = guild_id
    return schema


def guild_of(bind: Engine) -> str:
    """The guild whose tables a session's engine reads and writes, from the schema it was pointed at."""
    schema = (bind.get_execution_options().get("schema_translate_map") or {}).get(None, "")
    guild = _guild_by_schema.get(schema)
    if not guild:
        raise RuntimeError("This session isn't bound to a guild's schema.")
    return guild


def create_schema(guild_id: str) -> None:
    with session() as db:
        db.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema_for(guild_id)}"'))
        db.commit()


def drop_schema(guild_id: str) -> None:
    """A deleted guild's tables. The schema name comes from schema_for, so quoting it is safe."""
    with session() as db:
        db.execute(text(f'DROP SCHEMA IF EXISTS "{schema_for(guild_id)}" CASCADE'))
        db.commit()


def lock_key(name: str) -> int:
    """A stable 64-bit key for a PostgreSQL advisory lock."""
    return int.from_bytes(hashlib.blake2b(name.encode("utf-8"), digest_size=8).digest(), "big", signed=True)


@contextmanager
def advisory_lock(name: str) -> Iterator[Connection]:
    """One holder at a time, across every server instance, for as long as the with-block runs: for a guild's
    migration and the sign-in's refresh.

    The lock belongs to a transaction that stays open on one connection until the block ends, so the block's
    end lets go of it, whether it finishes or fails, and so does this process dying. A lock of the session
    would not do behind the hosted pooler: it passes its server connections on between transactions, so the
    unlock could land on another one and leave the lock with a connection nobody holds."""
    if engine is None:
        raise RuntimeError("No hosted database is configured (app/store.py).")
    key = lock_key(name)
    with engine.connect() as connection:
        deadline = time.monotonic() + LOCK_WAIT_S
        while not connection.execute(text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": key}).scalar():
            if time.monotonic() > deadline:
                raise TimeoutError(f"Still waiting for the lock {name!r} after {LOCK_WAIT_S:.0f} s.")
            connection.rollback()     # ends the attempt's transaction; the next one asks again
            time.sleep(0.25)
        try:
            yield connection
        except BaseException:
            connection.rollback()
            raise
        else:
            connection.commit()


# --- Tracked guilds --------------------------------------------------------------------------------------------

def list_guilds() -> list[dict]:
    with session() as db:
        rows = db.execute(select(*[guilds_table.c[f] for f in GUILD_FIELDS])
                          .order_by(guilds_table.c.seq)).mappings().all()
    return [dict(row) for row in rows]


def put_guild(data: dict) -> None:
    """Insert or update one guild; a new one goes last."""
    values = {f: ((data.get(f) or "") if f in _NOT_NULL_TEXT else data.get(f)) for f in GUILD_FIELDS}
    next_seq = select(func.coalesce(func.max(guilds_table.c.seq), 0) + 1).scalar_subquery()
    with session() as db:
        db.execute(insert(guilds_table).values(**values, seq=next_seq)
                   .on_conflict_do_update(index_elements=[guilds_table.c.id], set_=values))
        db.commit()


def delete_guild(guild_id: str) -> None:
    with session() as db:
        db.execute(delete(guilds_table).where(guilds_table.c.id == guild_id))
        db.execute(delete(reports_table).where(reports_table.c.guild_id == guild_id))
        db.execute(delete(cache_table).where(cache_table.c.guild_id == guild_id))
        db.commit()


# --- Settings ---------------------------------------------------------------------------------------------------

def get_setting(key: str) -> Any:
    with session() as db:
        row = db.execute(select(settings_table.c.value).where(settings_table.c.key == key)).scalar_one_or_none()
    return None if row is None else json.loads(row)


def put_setting(key: str, value: Any) -> None:
    encoded = json.dumps(value)
    with session() as db:
        db.execute(insert(settings_table).values(key=key, value=encoded)
                   .on_conflict_do_update(index_elements=[settings_table.c.key], set_={"value": encoded}))
        db.commit()


def delete_setting(key: str) -> None:
    with session() as db:
        db.execute(delete(settings_table).where(settings_table.c.key == key))
        db.commit()


# --- Warcraft Logs response cache -------------------------------------------------------------------------------

def cache_get(guild_id: str, key: str) -> Optional[dict]:
    with session() as db:
        body = db.execute(select(cache_table.c.body)
                          .where(cache_table.c.guild_id == guild_id, cache_table.c.key == key)).scalar_one_or_none()
    return None if body is None else json.loads(zlib.decompress(bytes(body)))


def cache_put(guild_id: str, report_code: str, key: str, data: dict) -> None:
    body = zlib.compress(json.dumps(data, separators=(",", ":")).encode())
    with session() as db:
        db.execute(insert(cache_table).values(guild_id=guild_id, key=key, report_code=report_code, body=body)
                   .on_conflict_do_update(index_elements=[cache_table.c.guild_id, cache_table.c.key],
                                          set_={"report_code": report_code, "body": body}))
        db.commit()


def cache_sync_report(guild_id: str, report_code: str, end_time: Optional[int]) -> None:
    """Drop the guild's cached responses of a report if it changed since they were cached (live logging
    appends fights)."""
    with session() as db:
        old = db.execute(select(reports_table.c.end_time)
                         .where(reports_table.c.guild_id == guild_id,
                                reports_table.c.report_code == report_code)).scalar_one_or_none()
        if old is not None and old == end_time:
            return
        db.execute(delete(cache_table).where(cache_table.c.guild_id == guild_id,
                                              cache_table.c.report_code == report_code))
        if end_time is None:
            db.execute(delete(reports_table).where(reports_table.c.guild_id == guild_id,
                                                   reports_table.c.report_code == report_code))
        else:
            db.execute(insert(reports_table).values(guild_id=guild_id, report_code=report_code, end_time=end_time)
                       .on_conflict_do_update(index_elements=[reports_table.c.guild_id, reports_table.c.report_code],
                                              set_={"end_time": end_time}))
        db.commit()


# --- Files (Raidbots' data) -------------------------------------------------------------------------------------

def read_file(name: str) -> Optional[tuple[str, float]]:
    """A file's text and its age in seconds, or None when it was never stored."""
    with session() as db:
        row = db.execute(select(files_table.c.body, files_table.c.fetched_at)
                         .where(files_table.c.name == name)).first()
    if row is None:
        return None
    fetched_at = row[1] if row[1].tzinfo else row[1].replace(tzinfo=timezone.utc)
    return row[0], (datetime.now(timezone.utc) - fetched_at).total_seconds()


def write_file(name: str, body: str) -> None:
    now = datetime.now(timezone.utc)
    with session() as db:
        db.execute(insert(files_table).values(name=name, body=body, fetched_at=now)
                   .on_conflict_do_update(index_elements=[files_table.c.name],
                                          set_={"body": body, "fetched_at": now}))
        db.commit()


def delete_file(name: str) -> None:
    with session() as db:
        db.execute(delete(files_table).where(files_table.c.name == name))
        db.commit()


use_database(settings.database_url or None)
