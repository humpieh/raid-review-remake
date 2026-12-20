"""Phase 0 spike: the addresses the outside world calls.

- /api/system/tick: the every-minute trigger (cron-job.org). The live sync itself arrives in phase 3;
  today the route only reports that it ran.
- /api/system/db-check: can the deployed app reach its PostgreSQL database?

Both are guarded by a shared secret in the Authorization header, the way Vercel documents for scheduled
routes. With no CRON_SECRET configured they answer 503, so a deployment nobody set up can't be called.
"""
import os
import re
import secrets
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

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
    url = os.environ.get("DATABASE_URL", "")
    if not _authorized(request):
        return JSONResponse({"detail": "Unauthorized"}, status_code=401)
    if not url:
        return JSONResponse({"detail": "DATABASE_URL is not configured"}, status_code=503)
    started = time.perf_counter()
    try:
        # One connection for one query: no pool to keep alive in a serverless function.
        engine = create_engine(url, poolclass=NullPool, connect_args={"connect_timeout": 10})
        try:
            with engine.connect() as connection:
                server = connection.execute(text("SELECT version()")).scalar()
                database = connection.execute(text("SELECT current_database()")).scalar()
        finally:
            engine.dispose()
    except Exception as exc:  # report the kind of problem, never the credentials
        message = _SECRET_IN_URL.sub(r"\1••••@", str(exc))[:200]
        return JSONResponse({"detail": f"Database connection failed: {message}"}, status_code=502)
    return {
        "ok": True,
        "database": database,
        "server": server.split(",")[0],
        "milliseconds": round((time.perf_counter() - started) * 1000),
    }
