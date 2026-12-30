"""Background import queue: logs are imported one after another on a worker thread,
so the UI can queue several at once and keep working while they run.

Sequential on purpose — concurrent ingestions would race on creating the same
new Raider rows (unique names) in SQLite. Each ingestion already fetches its WCL
data in parallel, so the queue isn't the bottleneck.

One queue for every guild: each job carries its guild and is imported into that guild's database.

Desktop app: ImportQueue, the jobs in memory and a thread doing them.

Hosted (app/store.py): HostedImportQueue, the same four methods on jobs kept as rows of the storage, so
every server instance sees one queue. The work is done inside requests there (run_for), because a serverless
instance has no thread that outlives its request: whoever asks next continues the queue, a page waiting for
its imports (app/routers/wcl.py) or the minute trigger (app/routers/system.py).
"""
import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

from sqlalchemy import case, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert   # the hosted queue's tables: PostgreSQL only

from app import difficulty, guilds, store
from app.database import session_for
from app.services.ingestion import ingest_report
from app.services.wcl import WCL_WAIT_KEY, WCLRateLimited, wcl_waiting_until

logger = logging.getLogger(__name__)


@dataclass
class ImportJob:
    code: str
    title: str
    force: bool
    guild: str = ""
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


def _import(job: ImportJob, db, ingest: Callable) -> None:
    """Do one job on its guild's session and fill in its outcome. Raises when the import fails."""
    if job.update:
        report = ingest(job.code, db, force=False, update=True)
        job.new_pulls = report.new_pulls
        job.message = f"{report.new_pulls} new pull{'s' if report.new_pulls != 1 else ''}"
    else:
        report = ingest(job.code, db, force=job.force)
        job.new_pulls = len(report.fights)
        job.message = difficulty.of_pulls(report.fights)
    twins = report.twin_pulls if isinstance(getattr(report, "twin_pulls", None), int) else 0
    if twins:   # left out because the guild already holds them from another log of the raid (ingestion.py)
        job.message += f", {twins} pull{'s' if twins != 1 else ''} already imported from another log of the raid"
    job.title = report.title or job.title
    job.status = "done"
    if job.live:
        from app.services.live_import import live_imports   # lazy: it imports this module
        from app.models import Fight, Report
        total = (db.query(Fight).join(Report, Fight.report_id == Report.id)
                 .filter(Report.wcl_code == job.code).count())
        live_imports.get(job.guild).note_new_pulls(job.new_pulls, total)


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

    def cancel(self, guild: Optional[str] = None, code: Optional[str] = None) -> int:
        """Take queued jobs out of the queue: the one log, or every queued one of the guild (owner,
        2026-12-24: a way to interrupt a guild's imports). A log being imported right now is left to finish; a log
        is imported in one go. Returns how many were taken out."""
        with self._lock:
            gone = [key for key, job in self._jobs.items() if job.status == "queued"
                    and (guild is None or job.guild == guild) and (code is None or job.code == code)]
            for key in gone:
                del self._jobs[key]
            return len(gone)

    def clear_finished(self) -> list[dict]:
        """Remove and return finished (done/failed) jobs."""
        with self._lock:
            finished = [j for j in self._jobs.values() if j.status in ("done", "failed")]
            for j in finished:
                del self._jobs[(j.guild, j.code)]
            return [j.to_dict() for j in finished]

    def run_for(self, seconds: float) -> list[dict]:
        """The work is the thread's here, never a request's: this only reports the queue (the hosted queue's
        run_for does the work)."""
        return self.jobs()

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
                _import(job, db, self._ingest)
            except Exception as exc:
                db.rollback()
                logger.exception("Import of %s failed", job.code)
                job.message = str(exc)
                job.status = "failed"
            finally:
                db.close()


class HostedImportQueue:
    """The queue on a hosted deployment: the jobs are rows of the storage (app/store.py), so every server
    instance sees the same queue, and run_for does the work inside whatever request asks for it.

    One job runs at a time on all instances together: a job is taken (status running, attempts + 1) under a
    lock of the database, and only when no job is running anywhere. A taken job belongs to its taker until its
    lease runs out: a serverless instance can be cut off mid-import (a request may only run so long), and the
    next run_for then takes the job up again, up to MAX_ATTEMPTS times.
    """
    LEASE_S = 360               # longer than any request may run: a taker silent for longer is gone
    MAX_ATTEMPTS = 3
    FINISHED_KEPT_S = 24 * 60 * 60   # until the UI collects them (clear_finished), a day at most

    def __init__(self, ingest: Callable = ingest_report, session_factory: Callable = session_for):
        self._ingest = ingest
        self._session_factory = session_factory
        self._swept_at = 0.0                     # monotonic: when this instance last dropped old finished jobs

    def enqueue(self, code: str, title: str = "", force: bool = False, update: bool = False,
                live: bool = False, guild: Optional[str] = None, quiet_empty: bool = False) -> dict:
        """Queue a log for a guild (default: the one the app shows). A log already queued or running isn't
        queued twice; a finished one is replaced by the new request, which then waits at the end of the queue."""
        guild = guild or guilds.current_id()
        fresh = dict(guild_id=guild, code=code, title=(title or code)[:255], force=force, update=update,
                     live=live, quiet_empty=quiet_empty, new_pulls=0, status="queued", message="", attempts=0,
                     queued_at=datetime.now(timezone.utc), started_at=None, finished_at=None)
        jobs = store.jobs_table
        with store.session() as db:
            db.execute(insert(jobs).values(**fresh).on_conflict_do_update(
                index_elements=[jobs.c.guild_id, jobs.c.code], set_=fresh,
                where=jobs.c.status.notin_(("queued", "running"))))
            row = db.execute(select(jobs).where(jobs.c.guild_id == guild, jobs.c.code == code)).mappings().one()
            db.commit()
        return self._as_job(row)

    @staticmethod
    def _as_job(row) -> dict:
        """A row as the pages know a job (ImportJob.to_dict)."""
        return {"code": row["code"], "title": row["title"], "status": row["status"], "message": row["message"],
                "update": row["update"], "live": row["live"], "new_pulls": row["new_pulls"],
                "guild": row["guild_id"], "quiet_empty": row["quiet_empty"]}

    def jobs(self, guild: Optional[str] = None) -> list[dict]:
        jobs = store.jobs_table
        query = select(jobs).order_by(jobs.c.queued_at, jobs.c.id)
        if guild is not None:
            query = query.where(jobs.c.guild_id == guild)
        with store.session() as db:
            rows = db.execute(query).mappings().all()
        return [self._as_job(row) for row in rows]

    def active(self, guild: Optional[str] = None) -> bool:
        jobs = store.jobs_table
        query = select(func.count()).select_from(jobs).where(jobs.c.status.in_(("queued", "running")))
        if guild is not None:
            query = query.where(jobs.c.guild_id == guild)
        with store.session() as db:
            return bool(db.execute(query).scalar())

    def cancel(self, guild: Optional[str] = None, code: Optional[str] = None) -> int:
        """Take queued jobs out of the queue: the one log, or every queued one of the guild (owner,
        2026-12-24: a way to interrupt a guild's imports). A log being imported right now is left to finish; its
        job keeps its row, and what it writes is guarded as before. Returns how many were taken out."""
        jobs = store.jobs_table
        query = delete(jobs).where(jobs.c.status == "queued")
        if guild is not None:
            query = query.where(jobs.c.guild_id == guild)
        if code is not None:
            query = query.where(jobs.c.code == code)
        with store.session() as db:
            count = db.execute(query).rowcount
            db.commit()
        return count

    def clear_finished(self) -> list[dict]:
        """Remove and return finished (done/failed) jobs."""
        jobs = store.jobs_table
        with store.session() as db:
            rows = db.execute(select(jobs).where(jobs.c.status.in_(("done", "failed")))
                              .with_for_update()).mappings().all()
            if rows:
                db.execute(delete(jobs).where(jobs.c.id.in_([row["id"] for row in rows])))
                db.commit()
        return [self._as_job(row) for row in rows]

    def run_for(self, seconds: float) -> list[dict]:
        """Do the queue's work in the caller's request: whole jobs, one after another, for up to `seconds`,
        and one job at least. A log is imported in one go, so a job can take longer than `seconds`; the
        request must then still be running when the job ends, or the job waits for its lease to run out and
        is taken again (up to MAX_ATTEMPTS times). Returns the queue."""
        started = time.monotonic()
        if started - self._swept_at > 3600:       # not on every poll of every page
            self._swept_at = started
            self._drop_old_finished()
        while True:
            row = self._take()
            if row is None:
                break
            self._do(row)
            if time.monotonic() - started >= seconds:
                break
        return self.jobs()

    def _take(self) -> Optional[dict]:
        """The job for this instance to do now, marked running (its attempts counted); None when there is
        none: nothing is waiting, Warcraft Logs said to wait (wcl_waiting_until), or a job is running on some
        instance. Taken under a lock of the database, so two instances never take at once. Jobs never taken
        before a job that was cut off, so one long log doesn't hold the others up; a cut-off one is taken
        again up to MAX_ATTEMPTS times, past that it fails, and the next job is taken."""
        if wcl_waiting_until():
            return None
        jobs = store.jobs_table
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(seconds=self.LEASE_S)
        with store.advisory_lock("import-queue") as locked:
            running = locked.execute(select(jobs.c.id).where(
                jobs.c.status == "running", jobs.c.started_at >= cutoff).limit(1)).first()
            if running:
                return None
            while True:
                row = locked.execute(
                    select(jobs).where((jobs.c.status == "queued")
                                       | ((jobs.c.status == "running") & (jobs.c.started_at < cutoff)))
                    .order_by(case((jobs.c.attempts > 0, 1), else_=0), jobs.c.queued_at, jobs.c.id)
                    .limit(1).with_for_update()).mappings().first()
                if row is None:
                    return None
                if row["attempts"] < self.MAX_ATTEMPTS:
                    taken = locked.execute(
                        update(jobs).where(jobs.c.id == row["id"])
                        .values(status="running", started_at=now, attempts=jobs.c.attempts + 1, message="")
                        .returning(jobs)).mappings().first()
                    return dict(taken)
                locked.execute(update(jobs).where(jobs.c.id == row["id"]).values(
                    status="failed", finished_at=now,
                    message=f"Stopped by the server {row['attempts']} times before it finished: the log may be "
                            f"too long to import while hosted."))

    def _do(self, row: dict) -> None:
        """Import a taken job and record how it went, unless the job isn't this attempt's anymore."""
        job = ImportJob(code=row["code"], title=row["title"], force=row["force"], guild=row["guild_id"],
                        update=row["update"], live=row["live"], quiet_empty=row["quiet_empty"], status="running")
        db = self._session_factory(job.guild)
        try:
            _import(job, db, self._ingest)
        except WCLRateLimited as waiting:
            # Warcraft Logs said to wait: nothing this job did wrong. What it fetched is cached, its attempt
            # is returned, and no instance takes a job before Warcraft Logs allows requests again.
            db.rollback()
            logger.warning("Import of %s waits: %s", job.code, waiting)
            self._give_back(row, str(waiting))
            store.put_setting(WCL_WAIT_KEY, waiting.until)   # the client notes it too; this is for any other way
            return
        except Exception as exc:
            db.rollback()
            logger.exception("Import of %s failed", job.code)
            job.message = str(exc)
            job.status = "failed"
        finally:
            db.close()
        jobs = store.jobs_table
        with store.session() as db:
            db.execute(update(jobs).where(jobs.c.id == row["id"], jobs.c.status == "running",
                                          jobs.c.attempts == row["attempts"])
                       .values(status=job.status, message=job.message[:4000], title=job.title[:255],
                               new_pulls=job.new_pulls, finished_at=datetime.now(timezone.utc)))
            db.commit()

    def _give_back(self, row: dict, message: str) -> None:
        """A taken job goes back in the queue with its attempt returned, unless it isn't this attempt's anymore."""
        jobs = store.jobs_table
        with store.session() as db:
            db.execute(update(jobs).where(jobs.c.id == row["id"], jobs.c.status == "running",
                                          jobs.c.attempts == row["attempts"])
                       .values(status="queued", started_at=None, attempts=jobs.c.attempts - 1,
                               message=message[:2000]))
            db.commit()

    def _drop_old_finished(self) -> None:
        """Finished jobs wait for the UI to collect them (clear_finished); nobody collects those of the
        minute trigger's work, so they go after a day."""
        jobs = store.jobs_table
        with store.session() as db:
            db.execute(delete(jobs).where(jobs.c.status.in_(("done", "failed")), jobs.c.finished_at <
                                          datetime.now(timezone.utc) - timedelta(seconds=self.FINISHED_KEPT_S)))
            db.commit()


# Desktop: the queue in memory, a thread doing the work. Hosted: the storage's queue, requests doing the work.
import_queue = HostedImportQueue() if store.hosted() else ImportQueue()
