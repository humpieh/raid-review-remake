"""One SQLite database per guild (app/guilds.py). Requests use the guild picked in the sidebar; background
work (import queue, auto-import, live mode, Improve) opens the guild it was started for with session_for."""
import threading
from typing import Optional

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app import guilds

_lock = threading.Lock()
_makers: dict[str, sessionmaker] = {}


def _sqlite_pragmas(dbapi_conn, _):
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")      # readers don't block the ingest writer
    cur.execute("PRAGMA synchronous=NORMAL")    # safe with WAL, much faster commits
    cur.execute("PRAGMA foreign_keys=ON")
    cur.close()


def _maker(guild_id: str) -> sessionmaker:
    with _lock:
        if guild_id not in _makers:
            g = guilds.get(guild_id)
            if g is None:
                raise ValueError(f"Unknown guild {guild_id}")
            if g.db_path:
                g.db_path.parent.mkdir(parents=True, exist_ok=True)
            engine = create_engine(g.db_url, connect_args={"check_same_thread": False})
            event.listen(engine, "connect", _sqlite_pragmas)
            _makers[guild_id] = sessionmaker(bind=engine)
        return _makers[guild_id]


def engine_for(guild_id: str) -> Engine:
    return _maker(guild_id).kw["bind"]


def session_for(guild_id: str) -> Session:
    return _maker(guild_id)()


def SessionLocal() -> Session:
    """A session on the guild the app shows now."""
    return session_for(guilds.current_id())


def dispose(guild_id: str) -> None:
    """Close a guild's connections (before its files are deleted)."""
    with _lock:
        maker: Optional[sessionmaker] = _makers.pop(guild_id, None)
    if maker:
        maker.kw["bind"].dispose()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
