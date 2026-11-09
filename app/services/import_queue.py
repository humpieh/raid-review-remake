"""Background import queue: logs are imported one after another on a worker thread,
so the UI can queue several at once and keep working while they run.

Sequential on purpose — concurrent ingestions would race on creating the same
new Raider rows (unique names) in SQLite. Each ingestion already fetches its WCL
data in parallel, so the queue isn't the bottleneck.

One queue for every guild: each job carries its guild and is imported into that guild's database.
"""
import logging
import threading
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Optional

from app import guilds
from app.database import session_for
from app.services.ingestion import ingest_report

logger = logging.getLogger(__name__)


@dataclass
class ImportJob:
    code: str
    title: str
    force: bool
    guild: str = guilds.DEFAULT_ID
    update: bool = False            # only the pulls added since it was imported
    live: bool = False              # queued by live mode (app/services/live_import.py)
    quiet_empty: bool = False       # a log with no Mythic pull isn't an error (a guild's tier import)
    new_pulls: int = 0
    status: str = "queued"          # queued | running | done | failed
    message: str = ""
    queued_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> dict:
        return {"code": self.code, "title": self.title, "status": self.status, "message": self.message,
                "update": self.update, "live": self.live, "new_pulls": self.new_pulls, "guild": self.guild,
                "quiet_empty": self.quiet_empty}


class ImportQueue:
    def __init__(self, ingest: Callable = ingest_report, session_factory: Callable = session_for):
        self._ingest = ingest
        self._session_factory = session_factory
        self._jobs: dict[tuple, ImportJob] = {}        # (guild, code); insertion order = queue order
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._worker: Optional[threading.Thread] = None

    def enqueue(self, code: str, title: str = "", force: bool = False, update: bool = False,
                live: bool = False, guild: Optional[str] = None, quiet_empty: bool = False) -> ImportJob:
        """Queue a log for a guild (default: the one the app shows). A log already queued or running
        isn't queued twice; a finished one is replaced by the new request."""
        guild = guild or guilds.current_id()
        key = (guild, code)
        with self._lock:
            job = self._jobs.get(key)
            if job and job.status in ("queued", "running"):
                return job
            self._jobs.pop(key, None)
            job = self._jobs[key] = ImportJob(code=code, title=title or code, force=force, update=update,
                                                 live=live, guild=guild, quiet_empty=quiet_empty)
            if not self._worker or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._run, name="import-queue", daemon=True)
                self._worker.start()
        self._wake.set()
        return job

    def jobs(self, guild: Optional[str] = None) -> list[dict]:
        with self._lock:
            return [j.to_dict() for j in self._jobs.values() if guild is None or j.guild == guild]

    def active(self, guild: Optional[str] = None) -> bool:
        with self._lock:
            return any(j.status in ("queued", "running") for j in self._jobs.values()
                       if guild is None or j.guild == guild)

    def clear_finished(self) -> list[dict]:
        """Remove and return finished (done/failed) jobs."""
        with self._lock:
            finished = [j for j in self._jobs.values() if j.status in ("done", "failed")]
            for j in finished:
                del self._jobs[(j.guild, j.code)]
            return [j.to_dict() for j in finished]

    def _next(self) -> Optional[ImportJob]:
        with self._lock:
            job = next((j for j in self._jobs.values() if j.status == "queued"), None)
            if job:
                job.status = "running"
            return job

    def _run(self) -> None:
        while True:
            job = self._next()
            if job is None:
                self._wake.clear()
                if not self._wake.wait(timeout=30):   # idle: let the thread end
                    with self._lock:
                        if not any(j.status == "queued" for j in self._jobs.values()):
                            self._worker = None
                            return
                continue
            db = self._session_factory(job.guild)
            try:
                if job.update:
                    report = self._ingest(job.code, db, force=False, update=True)
                    job.new_pulls = report.new_pulls
                    job.message = f"{report.new_pulls} new pull{'s' if report.new_pulls != 1 else ''}"
                else:
                    report = self._ingest(job.code, db, force=job.force)
                    job.new_pulls = len(report.fights)
                    job.message = f"{len(report.fights)} mythic pulls"
                job.title = report.title or job.title
                job.status = "done"
                if job.live:
                    from app.services.live_import import live_imports   # lazy: it imports this module
                    from app.models import Fight, Report
                    total = (db.query(Fight).join(Report, Fight.report_id == Report.id)
                             .filter(Report.wcl_code == job.code).count())
                    live_imports.get(job.guild).note_new_pulls(job.new_pulls, total)
            except Exception as exc:
                db.rollback()
                logger.exception("Import of %s failed", job.code)
                job.message = str(exc)
                job.status = "failed"
            finally:
                db.close()


import_queue = ImportQueue()
