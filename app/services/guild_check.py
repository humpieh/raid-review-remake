"""Guild check: a temporary look at another guild's logs (owner, 2026-11-06: scouting a guild we might recruit
from). Their pulls go into a scratch SQLite file next to the real database, imported with the normal
import code in scout mode (deaths and mechanics only), so nothing here ever reaches our own stats,
validate.py or the audits. Importing a new set of logs or pressing Clear deletes the file.
"""
import threading
from pathlib import Path
from typing import Optional

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.config import DATA_DIR
from app.models import Base
from app.services.import_queue import ImportQueue
from app.services.ingestion import _extract_code, run_ingestion

SCRATCH_DB = DATA_DIR / "guildcheck.db"

_lock = threading.Lock()
_engine = None
_Session: Optional[sessionmaker] = None


def _files(path: Path) -> list[Path]:
    return [path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")]


def _sessionmaker() -> sessionmaker:
    """The scratch DB's sessions; the file and its tables are made on first use."""
    global _engine, _Session
    with _lock:
        if _Session is None:
            _engine = create_engine(f"sqlite:///{SCRATCH_DB.as_posix()}", connect_args={"check_same_thread": False})

            @event.listens_for(_engine, "connect")
            def _pragmas(conn, _):
                cur = conn.cursor()
                cur.execute("PRAGMA journal_mode=WAL")
                cur.execute("PRAGMA foreign_keys=ON")
                cur.close()

            Base.metadata.create_all(_engine)
            _Session = sessionmaker(bind=_engine)
        return _Session


def scratch_session() -> Session:
    return _sessionmaker()()


def has_data() -> bool:
    return SCRATCH_DB.exists()


def clear() -> None:
    """Delete the scratch DB (the next import starts a fresh one)."""
    global _engine, _Session
    with _lock:
        if _engine is not None:
            _engine.dispose()
        _engine = _Session = None
        for f in _files(SCRATCH_DB):
            f.unlink(missing_ok=True)


def _scout_ingest(code: str, db: Session, force: bool = False, update: bool = False):
    return run_ingestion(code, db, force=force, update=update, scout=True)


queue = ImportQueue(ingest=_scout_ingest, session_factory=scratch_session)


def start(urls: list[str]) -> list[str]:
    """Replace whatever is there with these logs: clear, then queue each (one after another).
    Returns the log codes queued. Raises ValueError on an import still running or no valid log."""
    if queue.active():
        raise ValueError("An import is still running.")
    codes = list(dict.fromkeys(_extract_code(u) for u in urls if u.strip()))
    if not codes:
        raise ValueError("Paste at least one Warcraft Logs report link.")
    queue.clear_finished()
    clear()
    for code in codes:
        queue.enqueue(code)
    return codes
