"""Sign in with Warcraft Logs + the "your logs" dropdown (list and one-click import)."""
import logging
import time

import httpx
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.dependencies import flash
from app.models import Report
from app.services import wcl_auth
from app.services.ingestion import ingest_report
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
            }
            for r in data["reports"]
        ],
    }


@router.post("/wcl/import/{code}")
def wcl_import(request: Request, code: str, force: bool = False, db: Session = Depends(get_db)):
    try:
        report = ingest_report(code, db, force=force)
    except Exception as exc:
        db.rollback()
        logger.exception("Import of %s failed", code)
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=400)
    message = f"Imported “{report.title or code}” ({len(report.fights)} mythic pulls)."
    flash(request, message, "success")
    return {"ok": True, "message": message}
