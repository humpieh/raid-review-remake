"""Phase 0 spike: the addresses the outside world calls.

- /api/system/tick: the every-minute trigger (cron-job.org). A hosted deployment has no threads of its own,
  so the trigger does their work: live mode looks for tonight's new pulls, queued imports advance for a
  short while, and auto-import checks the guilds whose turn it is (_hosted_work).
- /api/system/db-check: the deployed app's storage: can it reach its PostgreSQL database, do the storage
  tables exist, and is every guild's schema at its latest migration?

Both need the CRON_SECRET bearer token, the way Vercel documents for scheduled routes. With no CRON_SECRET
configured they answer 503, so a deployment nobody set up can't be called.
"""
import os
import re
import secrets
import time
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app import guilds, store
from app.db_setup import is_current
from app.services.auto_import import auto_importer
from app.services.import_queue import import_queue
from app.services.live_import import live_imports

router = APIRouter(prefix="/api/system")

# Anything like a password in a database address or an error message.
_SECRET_IN_URL = re.compile(r"(://[^:/@\s]+:)[^@\s]+@")


def _authorized(request: Request) -> bool:
    """True when CRON_SECRET is configured and the request carries it."""
    expected = os.environ.get("CRON_SECRET", "")
    given = request.headers.get("Authorization", "")
    return bool(expected and given and secrets.compare_digest(given, f"Bearer {expected}"))


# Hosted: how long the trigger's request works on the import queue. Short, as the trigger's caller waits for
# the answer; the next minute goes on where this one stopped.
TICK_WORK_S = 20


@router.api_route("/tick", methods=["GET", "POST"])
def tick(request: Request):
    if not os.environ.get("CRON_SECRET"):
        return JSONResponse({"detail": "CRON_SECRET is not configured"}, status_code=503)
    if not _authorized(request):
        return JSONResponse({"detail": "Unauthorized"}, status_code=401)
    return {"ok": True, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "hosted": _hosted_work()}


def _hosted_work() -> Optional[dict]:
    """What a hosted deployment's trigger does in its minute (app/store.py): the desktop app's threads' work,
    which no server instance can keep doing between requests. Queued imports advance for a short while (a page
    waiting for its imports does the same, app/routers/wcl.py), then auto-import checks the guilds whose turn
    it is. Nothing to do on the desktop app: None."""
    if not store.hosted():
        return None
    live = live_imports.check_due()       # tonight's log first: its update joins this minute's queue work
    jobs = import_queue.run_for(TICK_WORK_S)
    checked = [g.id for g in guilds.all_guilds() if auto_importer.check_due(g.id)]
    return {
        "liveChecked": live,
        "queue": {state: sum(job["status"] == status for job in jobs)
                  for state, status in (("waiting", "queued"), ("running", "running"),
                                        ("done", "done"), ("failed", "failed"))},
        "autoImportChecked": checked,
    }


@router.get("/db-check")
def db_check(request: Request):
    if not _authorized(request):
        return JSONResponse({"detail": "Unauthorized"}, status_code=401)
    if not store.hosted():
        return JSONResponse({"detail": "No hosted database is configured (DATABASE_URL)."}, status_code=503)
    started = time.perf_counter()
    try:
        with store.session() as db:
            server = db.execute(text("SELECT version()")).scalar()
            database = db.execute(text("SELECT current_database()")).scalar()
    except Exception as exc:  # report the kind of problem, never the credentials
        message = _SECRET_IN_URL.sub(r"\1••••@", str(exc))[:200]
        return JSONResponse({"detail": f"Database connection failed: {message}"}, status_code=502)
    return {
        "ok": True,
        "database": database,
        "server": server.split(",")[0],
        "milliseconds": round((time.perf_counter() - started) * 1000),
        # The hosted state: the storage tables, and whether every guild's schema is up to date.
        "storage": {
            "tables": sorted(t.name for t in store.metadata.tables.values()),
            "guilds": [g.id for g in guilds.all_guilds()],
            "guildsNeedingMigration": [g.id for g in guilds.all_guilds() if not is_current(g.id)],
        },
    }
