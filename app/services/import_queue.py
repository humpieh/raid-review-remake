"""Background import queue: logs are imported one after another on a worker thread,
so the UI can queue several at once and keep working while they run.

Sequential on purpose — concurrent ingestions would race on creating the same
new Raider rows (unique names) in SQLite. Each ingestion already fetches its WCL
data in parallel, so the queue isn't the bottleneck.
"""
import logging
import threading
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Optional

from app.database import SessionLocal
from app.services.ingestion import ingest_report

logger = logging.getLogger(__name__)


@dataclass
class ImportJob:
    code: str
    title: str
    force: bool
    update: bool = False            # only the pulls added since it was imported
    live: bool = False              # queued by live mode (app/services/live_import.py)
    new_pulls: int = 0
    status: str = "queued"          # queued | running | done | failed
    message: str = ""
    queued_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> dict:
        return {"code": self.code, "title": self.title, "status": self.status, "message": self.message,
                "update": self.update, "live": self.live, "new_pulls": self.new_pulls}


class ImportQueue:
    def __init__(self, ingest: Callable = ingest_report, session_factory: Callable = SessionLocal):
        self._ingest = ingest
        self._session_factory = session_factory
        self._jobs: dict[str, ImportJob] = {}          # insertion order = queue order
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._worker: Optional[threading.Thread] = None

    def enqueue(self, code: str, title: str = "", force: bool = False, update: bool = False,
                live: bool = False) -> ImportJob:
        """Queue a log. A log already queued or running isn't queued twice; a finished
        one is replaced by the new request."""
        with self._lock:
            job = self._jobs.get(code)
            if job and job.status in ("queued", "running"):
                return job
            self._jobs.pop(code, None)
            job = self._jobs[code] = ImportJob(code=code, title=title or code, force=force, update=update,
                                                  live=live)
            if not self._worker or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._run, name="import-queue", daemon=True)
                self._worker.start()
        self._wake.set()
        return job

    def jobs(self) -> list[dict]:
        with self._lock:
            return [j.to_dict() for j in self._jobs.values()]

    def active(self) -> bool:
        with self._lock:
            return any(j.status in ("queued", "running") for j in self._jobs.values())

    def clear_finished(self) -> list[dict]:
        """Remove and return finished (done/failed) jobs."""
        with self._lock:
            finished = [j for j in self._jobs.values() if j.status in ("done", "failed")]
            for j in finished:
                del self._jobs[j.code]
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
            db = self._session_factory()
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
                    from app.services.live_import import live_importer   # lazy: it imports this module
                    from app.models import Fight, Report
                    total = (db.query(Fight).join(Report, Fight.report_id == Report.id)
                             .filter(Report.wcl_code == job.code).count())
                    live_importer.note_new_pulls(job.new_pulls, total)
            except Exception as exc:
                db.rollback()
                logger.exception("Import of %s failed", job.code)
                job.message = str(exc)
                job.status = "failed"
            finally:
                db.close()


import_queue = ImportQueue()
