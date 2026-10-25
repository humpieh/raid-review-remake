"""Sign in with Warcraft Logs + the "your logs" dropdown (list and one-click import)."""
import logging
import time

import httpx
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.dependencies import flash
from app.models import Report
from app.services import wcl_auth
from app.services.import_queue import import_queue
from app.services.wcl import WCLClient

logger = logging.getLogger(__name__)
router = APIRouter()

_REPORTS_CACHE_SECONDS = 60
_reports_cache: dict = {"at": 0.0, "data": None}


def _redirect_uri(request: Request) -> str:
    return str(request.base_url) + "auth/wcl/callback"


@router.get("/auth/wcl/login")
def wcl_login(request: Request):
    state = wcl_auth.new_state()
    request.session["wcl_oauth_state"] = state
    wcl_auth.signin_pending = True
    return RedirectResponse(wcl_auth.authorize_url(_redirect_uri(request), state), status_code=302)


@router.get("/auth/wcl/callback")
def wcl_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    expected = request.session.pop("wcl_oauth_state", None)
    wcl_auth.signin_pending = False
    if error or not code:
        flash(request, f"Warcraft Logs sign-in was cancelled{f' ({error})' if error else ''}.", "warning")
    elif not expected or state != expected:
        flash(request, "Warcraft Logs sign-in failed (state mismatch) — please try again.", "danger")
    else:
        try:
            wcl_auth.exchange_code(code, _redirect_uri(request))
            _reports_cache["data"] = None
            flash(request, "Signed in to Warcraft Logs.", "success")
        except httpx.HTTPError as exc:
            logger.exception("WCL token exchange failed")
            flash(request, f"Warcraft Logs sign-in failed: {exc}", "danger")
    return RedirectResponse("/dashboard", status_code=302)


@router.post("/auth/wcl/logout")
def wcl_logout():
    wcl_auth.sign_out()
    _reports_cache["data"] = None
    return JSONResponse({"ok": True})


def _fetch_my_reports(token: str) -> dict:
    """Logs for the configured guild — or, with no guild set, personal logs plus every
    guild's logs — merged and newest first."""
    wcl = WCLClient(settings.wcl_client_id, settings.wcl_client_secret, user_token=token)
    user = wcl.fetch_current_user()
    guilds = user.get("guilds") or []
    wanted = settings.wcl_guild.strip().lower()
    by_code: dict[str, dict] = {}
    if wanted:
        guilds = [g for g in guilds if g["name"].lower() == wanted]
    else:
        by_code = {r["code"]: r for r in wcl.fetch_reports(user_id=user["id"])}
    for guild in guilds:
        for r in wcl.fetch_reports(guild_id=guild["id"]):
            by_code.setdefault(r["code"], r)
    reports = sorted(by_code.values(), key=lambda r: r["startTime"], reverse=True)
    return {"user": user["name"], "guild": guilds[0]["name"] if wanted and guilds else None,
            "guild_missing": bool(wanted and not guilds), "reports": reports}


@router.get("/wcl/reports")
def wcl_reports(refresh: bool = False, db: Session = Depends(get_db)):
    token = wcl_auth.get_user_token()
    if not token:
        return {"signed_in": False}

    if refresh or not _reports_cache["data"] or time.time() - _reports_cache["at"] > _REPORTS_CACHE_SECONDS:
        try:
            _reports_cache["data"] = _fetch_my_reports(token)
            _reports_cache["at"] = time.time()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 401:
                wcl_auth.sign_out()
                return {"signed_in": False}
            raise

    imported = {code for (code,) in db.query(Report.wcl_code).all()}
    job_status = {j["code"]: j for j in import_queue.jobs()}
    data = _reports_cache["data"]
    return {
        "signed_in": True,
        "user": data["user"],
        "guild": data["guild"],
        "guild_missing": settings.wcl_guild if data["guild_missing"] else None,
        "reports": [
            {
                "code": r["code"],
                "title": r.get("title") or r["code"],
                "start_time": r["startTime"],
                "zone": (r.get("zone") or {}).get("name"),
                "owner": (r.get("owner") or {}).get("name"),
                "guild": (r.get("guild") or {}).get("name"),
                "imported": r["code"] in imported,
                "job": job_status.get(r["code"]),
            }
            for r in data["reports"]
        ],
    }


class ImportRequest(BaseModel):
    logs: list[dict]   # [{"code": ..., "title": ..., "force": bool, "update": bool}]


@router.post("/wcl/import")
def wcl_import(body: ImportRequest):
    """Queue one or more logs for background import (see app/services/import_queue.py)."""
    for log in body.logs:
        import_queue.enqueue(log["code"], log.get("title", ""), bool(log.get("force")), bool(log.get("update")))
    return {"jobs": import_queue.jobs()}


class AutoImportRequest(BaseModel):
    enabled: bool


@router.get("/wcl/auto-import")
def wcl_auto_import_status():
    from app.services.auto_import import auto_importer
    return auto_importer.status()


@router.post("/wcl/auto-import")
def wcl_auto_import_toggle(body: AutoImportRequest):
    from app.services.auto_import import auto_importer, set_enabled
    set_enabled(body.enabled)
    if body.enabled:
        auto_importer.check_now()   # don't wait 10 minutes for the first check
    return auto_importer.status()


@router.get("/wcl/live")
def wcl_live_status():
    from app.services.live_import import live_importer
    return live_importer.status()


@router.post("/wcl/live")
def wcl_live_toggle(body: AutoImportRequest):
    from app.services.live_import import live_importer
    live_importer.set_enabled(body.enabled)
    return live_importer.status()


@router.get("/wcl/import/status")
def wcl_import_status():
    return {"active": import_queue.active(), "jobs": import_queue.jobs()}


@router.post("/wcl/import/finish")
def wcl_import_finish(request: Request):
    """Called by the UI once the queue is idle: turns the finished jobs into a flash
    message for the reloaded page and clears them. `reload` is false when only live-mode
    checks finished with nothing new (no pull yet, or no Mythic pull in the log yet)."""
    finished = import_queue.clear_finished()
    quiet = [j for j in finished if j["live"] and (
        (j["status"] == "done" and not j["new_pulls"])
        or (j["status"] == "failed" and j["message"].startswith("No mythic boss fights")))]
    finished = [j for j in finished if j not in quiet]
    done = [j for j in finished if j["status"] == "done"]
    failed = [j for j in finished if j["status"] == "failed"]
    imported = [j for j in done if not j["update"]]
    if imported:
        names = ", ".join(f"“{j['title']}”" for j in imported)
        flash(request, f"Imported {len(imported)} log{'s' if len(imported) != 1 else ''}: {names}.", "success")
    for j in done:
        if j["update"]:
            flash(request, f"Updated “{j['title']}”: {j['message']}.", "success")
    for j in failed:
        flash(request, f"Import of “{j['title']}” failed: {j['message']}", "danger")
    return {"done": len(done), "failed": len(failed), "reload": bool(finished)}
