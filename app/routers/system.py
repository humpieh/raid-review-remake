"""Phase 0 spike: the addresses the outside world calls.

- /api/system/tick: the every-minute trigger (cron-job.org). The live sync itself arrives in phase 3;
  today the route only reports that it ran.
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

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app import guilds, store
from app.db_setup import is_current

router = APIRouter(prefix="/api/system")

# Anything like a password in a database address or an error message.
_SECRET_IN_URL = re.compile(r"(://[^:/@\s]+:)[^@\s]+@")


def _authorized(request: Request) -> bool:
    """True when CRON_SECRET is configured and the request carries it."""
    expected = os.environ.get("CRON_SECRET", "")
    given = request.headers.get("Authorization", "")
    return bool(expected and given and secrets.compare_digest(given, f"Bearer {expected}"))


@router.api_route("/tick", methods=["GET", "POST"])
def tick(request: Request):
    if not os.environ.get("CRON_SECRET"):
        return JSONResponse({"detail": "CRON_SECRET is not configured"}, status_code=503)
    if not _authorized(request):
        return JSONResponse({"detail": "Unauthorized"}, status_code=401)
    return {"ok": True, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}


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
