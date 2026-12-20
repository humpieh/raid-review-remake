"""One database per guild (app/guilds.py). Requests use the guild picked in the sidebar; background
work (import queue, auto-import, live mode, Improve) opens the guild it was started for with session_for.

Desktop app: one SQLite file per guild.

Hosted (app/store.py): one PostgreSQL database, and a guild's tables are the ones in its own schema. The
engine is that database pointed at the schema (SQLAlchemy's schema translation), so every query in the app
reads and writes that guild's tables alone, unchanged. Each transaction also stands inside the schema
(search_path), so a bare table name in raw SQL, should there ever be one, means the same tables.
"""
import threading
from typing import Optional

from fastapi import Request
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app import difficulty, guilds, store

_lock = threading.Lock()
_makers: dict[str, sessionmaker] = {}


def _sqlite_pragmas(dbapi_conn, _):
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")      # readers don't block the ingest writer
    cur.execute("PRAGMA synchronous=NORMAL")    # safe with WAL, much faster commits
    cur.execute("PRAGMA foreign_keys=ON")
    cur.close()


def _guild_sessionmaker(engine: Engine, schema: str) -> sessionmaker:
    def _stand_in_schema(session, transaction, connection) -> None:
        """Every transaction of a guild's session stands inside the guild's schema, where a bare table name in
        raw SQL would mean its tables (a safety net: the app's own queries name the schema). For the
        transaction only, as the hosted database is reached through a pooler that passes its server
        connections on between transactions (app/store.py)."""
        connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))

    class GuildSession(Session):
        pass

    # Registered, not written as a method of the class: as a method this SQLAlchemy doesn't call it.
    event.listen(GuildSession, "after_begin", _stand_in_schema)
    return sessionmaker(bind=engine, class_=GuildSession)


def _make_sessionmaker(guild: guilds.Guild, guild_id: str) -> sessionmaker:
    if store.hosted():
        # The hosted database, with every table name without a schema meaning this guild's schema.
        schema = store.schema_for(guild_id)
        engine = store.engine.execution_options(schema_translate_map={None: schema})
        return _guild_sessionmaker(engine, schema)
    if guild.db_path:
        guild.db_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(guild.db_url, connect_args={"check_same_thread": False})
    event.listen(engine, "connect", _sqlite_pragmas)
    return sessionmaker(bind=engine)


def _maker(guild_id: str) -> sessionmaker:
    with _lock:
        if guild_id not in _makers:
            guild = guilds.get(guild_id)
            if guild is None:
                raise ValueError(f"Unknown guild {guild_id}")
            _makers[guild_id] = _make_sessionmaker(guild, guild_id)
        return _makers[guild_id]


def engine_for(guild_id: str) -> Engine:
    return _maker(guild_id).kw["bind"]


def session_for(guild_id: str) -> Session:
    return _maker(guild_id)()


def SessionLocal() -> Session:
    """A session on the guild the app shows now."""
    return session_for(guilds.current_id())


def dispose(guild_id: str) -> None:
    """Forget a guild's sessions (before its database is deleted)."""
    with _lock:
        maker: Optional[sessionmaker] = _makers.pop(guild_id, None)
    if maker and not store.hosted():
        maker.kw["bind"].dispose()   # hosted: the engine is the shared database's, only its pointing goes


def get_db(request: Request = None):
    db = SessionLocal()
    db.info["difficulty_view"] = difficulty.current_id()   # a page's session sees one difficulty (app/difficulty.py)
    if request is not None:
        request.state.db = db                              # its template counts the switch's pulls with it
    try:
        yield db
    finally:
        db.close()
