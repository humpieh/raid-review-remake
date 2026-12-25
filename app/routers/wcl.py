"""Sign in with Warcraft Logs + the Ingest dropdown (the shown guild's logs, one-click import, auto-import and
live mode for that guild)."""
import logging
import time
from datetime import datetime, timezone
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app import guilds, store
from app.database import get_db, session_for
from app.dependencies import flash, safe_next
from app.models import Report
from app.services import wcl_auth
from app.services.import_queue import import_queue
from app.services.guild_logs import guild_reports
from app.services.wcl import WCLRateLimited, WCLTimeoutError, wcl_waiting_until

logger = logging.getLogger(__name__)
router = APIRouter()

_REPORTS_CACHE_SECONDS = 60
_reports_cache: dict = {}   # guild id -> {"at": time, "data": ...}
POINTS_QUERY = "{ rateLimitData { limitPerHour pointsSpentThisHour pointsResetIn } }"
POINTS_EVERY_S = 60
_points_read: dict = {}   # {"at": when read, "data": the answer}: the read is a request, so once a minute at most


def _waiting_for_wcl() -> Optional[str]:
    """Hosted: when Warcraft Logs allows requests again, if it said to wait (app/services/wcl.py). The pages
    show it while the queue waits for that."""
    until = wcl_waiting_until()
    return until.isoformat(timespec="seconds") if until else None


def _redirect_uri(request: Request) -> str:
    return str(request.base_url) + "auth/wcl/callback"


_APP = "/live/"      # where the Angular app is served (app/main.py)


@router.get("/auth/wcl/login")
def wcl_login(request: Request, next: str = ""):
    """Starts the sign-in at Warcraft Logs; wcl_callback comes back to `next`, a page of this site."""
    state = wcl_auth.new_state()
    request.session["wcl_oauth_state"] = state
    request.session["wcl_oauth_next"] = next     # kept with the state, so nobody can change it on the way
    wcl_auth.signin_pending = True
    return RedirectResponse(wcl_auth.authorize_url(_redirect_uri(request), state), status_code=302)


def _into_app(back: str, outcome: str) -> Optional[str]:
    """The address that opens the app on the page the sign-in started from, with how it went for that page to say
    (the app shows no flash messages, so one would wait there until a server-rendered page is opened). None when
    `back` isn't a page of the app."""
    if back != _APP and not back.startswith(_APP + "#"):
        return None
    page = back[len(_APP):] or "#/ingest"      # a bare app address: the page that says how it went
    return f"{_APP}{page}{'&' if '?' in page else '?'}wcl={outcome}"


@router.get("/auth/wcl/callback")
def wcl_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    expected = request.session.pop("wcl_oauth_state", None)
    back = safe_next(request.session.pop("wcl_oauth_next", ""))
    wcl_auth.signin_pending = False
    outcome, message, category = "signed-in", "Signed in to Warcraft Logs.", "success"
    if error or not code:
        outcome, message, category = ("cancelled",
                                      f"Warcraft Logs sign-in was cancelled{f' ({error})' if error else ''}.", "warning")
    elif not expected or state != expected:
        outcome, message, category = ("failed",
                                      "Warcraft Logs sign-in failed (state mismatch) — please try again.", "danger")
    else:
        try:
            wcl_auth.exchange_code(code, _redirect_uri(request))
            _reports_cache.clear()
        except httpx.HTTPError as exc:
            logger.exception("WCL token exchange failed")
            outcome, message, category = "failed", f"Warcraft Logs sign-in failed: {exc}", "danger"
    into_app = _into_app(back, outcome)
    if into_app:
        return RedirectResponse(into_app, status_code=302)
    flash(request, message, category)
    return RedirectResponse(back, status_code=302)


@router.post("/auth/wcl/logout")
def wcl_logout():
    wcl_auth.sign_out()
    _reports_cache.clear()
    return JSONResponse({"ok": True})


def _stored_logs(gid: str) -> tuple[set, list]:
    """The guild's imported logs and its pulls' difficulties, read in the guild's own session, which sees both
    difficulties (a page's session sees one). Empty for a guild whose database has no tables yet."""
    from app.models import Fight
    try:
        with session_for(gid) as own:
            imported = {code for (code,) in own.query(Report.wcl_code)}
            pulls = own.query(Report.wcl_code, Fight.difficulty).join(Fight, Fight.report_id == Report.id).distinct().all()
    except OperationalError:
        return set(), []
    return imported, pulls


def _log_kinds(gid: str, codes: list[str]) -> dict:
    """Each listed log's difficulties as the site knows them without asking Warcraft Logs: remembered from the
    difficulty check (app/services/log_kinds.py), or, for an imported log, from its stored pulls (Heroic and Mythic;
    lower ones are not stored). A log that is neither is None: the page then asks (POST /wcl/reports/check)."""
    from app import difficulty
    from app.services import log_kinds
    known = log_kinds.load(gid)
    for code, pull_difficulty in _stored_logs(gid)[1]:
        kind = known.setdefault(code, {"mythic": False, "heroic": False, "lower": False})
        if pull_difficulty == difficulty.MYTHIC:
            kind["mythic"] = True
        elif pull_difficulty == difficulty.HEROIC:
            kind["heroic"] = True
    return {code: known.get(code) for code in codes}


@router.get("/wcl/reports")
def wcl_reports(refresh: bool = False, db: Session = Depends(get_db)):
    token = wcl_auth.get_user_token()
    if not token:
        return {"signed_in": False}

    gid = guilds.current_id()
    cached = _reports_cache.get(gid)
    if refresh or not cached or time.time() - cached["at"] > _REPORTS_CACHE_SECONDS:
        try:
            cached = _reports_cache[gid] = {"data": guild_reports(token, gid), "at": time.time()}
        except WCLRateLimited as waiting:
            # Hosted, Warcraft Logs said to wait: say when, at once (the client didn't sit out the wait).
            return {"signed_in": True, "reports": [], "waiting_for_wcl":
                    datetime.fromtimestamp(waiting.until, tz=timezone.utc).isoformat(timespec="seconds")}
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 401:
                wcl_auth.sign_out()
                return {"signed_in": False}
            raise

    imported = {code for (code,) in db.query(Report.wcl_code).all()}
    job_status = {j["code"]: j for j in import_queue.jobs(gid)}
    data = cached["data"]
    kinds = _log_kinds(gid, [r["code"] for r in data["reports"]])
    return {
        "signed_in": True,
        "user": data["user"],
        "guild": data["guild"],
        "guild_missing": guilds.get(gid).name if data["guild_missing"] else None,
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
                "kinds": kinds.get(r["code"]),
            }
            for r in data["reports"]
        ],
    }


_checking: dict = {}   # guild id -> when its difficulty check began, in this server process


@router.post("/wcl/reports/check")
def wcl_reports_check():
    """Read the difficulties of the listed logs that are not known yet (owner, 2026-12-24: automatic, every time
    the list loads, with no cap): 1 Warcraft Logs point a log, remembered for good. Imported logs and logs with a
    job are left out: theirs follow from their pulls. Two pages asking at once read once, as far as this server
    sees. Answers with what it learned."""
    from app.services import log_kinds
    from app.services.guild_logs import client_for
    gid = guilds.current_id()
    token = wcl_auth.get_user_token()
    cached = _reports_cache.get(gid)
    if not token or not cached:
        return {"kinds": {}, "checked": 0, "waitingForWcl": None}
    if time.time() - _checking.get(gid, 0) < 20:
        return {"kinds": {}, "checked": 0, "waitingForWcl": None}
    _checking[gid] = time.time()
    try:
        imported = _stored_logs(gid)[0]
        active = {j["code"] for j in import_queue.jobs(gid) if j["status"] in ("queued", "running")}
        known = log_kinds.load(gid)
        todo = [r["code"] for r in cached["data"]["reports"]
                if r["code"] not in known and r["code"] not in imported and r["code"] not in active]
        if not todo:
            return {"kinds": {}, "checked": 0, "waitingForWcl": None}
        try:
            fights = client_for(token).fetch_fight_difficulties(todo)
        except WCLRateLimited as waiting:
            # Hosted, Warcraft Logs said to wait: say when, as the list does.
            return {"kinds": {}, "checked": 0, "waitingForWcl":
                    datetime.fromtimestamp(waiting.until, tz=timezone.utc).isoformat(timespec="seconds")}
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 401:
                wcl_auth.sign_out()
                return {"kinds": {}, "checked": 0, "waitingForWcl": None}
            raise
        kinds = {code: log_kinds.kind_of(f) for code, f in fights.items()}
        log_kinds.record(gid, kinds)
        return {"kinds": kinds, "checked": len(todo), "waitingForWcl": None}
    finally:
        _checking.pop(gid, None)


class ImportRequest(BaseModel):
    logs: list[dict]   # [{"code": ..., "title": ..., "force": bool, "update": bool}]


@router.post("/wcl/import")
def wcl_import(body: ImportRequest):
    """Queue one or more logs for background import (see app/services/import_queue.py)."""
    gid = guilds.current_id()
    for log in body.logs:
        import_queue.enqueue(log["code"], log.get("title", ""), bool(log.get("force")), bool(log.get("update")),
                             guild=gid)
    return {"jobs": import_queue.jobs()}


class CancelRequest(BaseModel):
    code: str | None = None     # one log; left out: every queued log
    guild: str | None = None    # whose: left out with a code, the one the app shows; left out without, every guild's


@router.post("/wcl/import/cancel")
def wcl_import_cancel(body: CancelRequest):
    """Take queued imports back out (owner, 2026-12-24: a way to interrupt a guild's imports): the one log, or
    every queued log of a guild, or of all of them. A log being imported right now finishes; a log is imported in
    one go. Answers as the status does, so the page shows the queue as it stands."""
    guild = body.guild or (guilds.current_id() if body.code is not None else None)
    cancelled = import_queue.cancel(guild, body.code)
    return {"cancelled": cancelled, "active": import_queue.active(), "jobs": import_queue.jobs(),
            "waitingForWcl": _waiting_for_wcl()}


@router.get("/wcl/points")
def wcl_points():
    """Warcraft Logs' own count of this hour's points (owner, 2026-12-25: shown on Ingest): how many are used,
    and when the hour's allowance comes back. Asked with the credentials the imports use (the officer's sign-in
    when there is one). While Warcraft Logs said to wait, that time is the answer and nothing is asked. The read
    is a request itself, so it is made at most once a minute, whoever asks."""
    from app.services.guild_logs import client_for
    until = wcl_waiting_until()
    if until:
        return {"limit": None, "spent": None, "resets_at": until.isoformat(timespec="seconds")}
    if _points_read and time.time() - _points_read["at"] < POINTS_EVERY_S:
        return _points_read["data"]
    try:
        rate = client_for().query(POINTS_QUERY)["rateLimitData"]
        data = {
            "limit": rate.get("limitPerHour"),
            "spent": rate.get("pointsSpentThisHour"),
            "resets_at": datetime.fromtimestamp(time.time() + float(rate.get("pointsResetIn") or 0),
                                                tz=timezone.utc).isoformat(timespec="seconds"),
        }
    except WCLRateLimited as waiting:
        data = {"limit": None, "spent": None,
                "resets_at": datetime.fromtimestamp(waiting.until, tz=timezone.utc).isoformat(timespec="seconds")}
    except (httpx.HTTPError, WCLTimeoutError):
        data = {"limit": None, "spent": None, "resets_at": None, "error": "Warcraft Logs did not answer."}
    _points_read.update(at=time.time(), data=data)
    return data


class AutoImportRequest(BaseModel):
    enabled: bool


@router.get("/wcl/auto-import")
def wcl_auto_import_status():
    from app.services.auto_import import auto_importer
    return auto_importer.status(guilds.current_id())


@router.post("/wcl/auto-import")
def wcl_auto_import_toggle(body: AutoImportRequest):
    """Auto-import on/off for the guild the app shows (each guild has its own switch)."""
    from app.services.auto_import import auto_importer, set_enabled
    gid = guilds.current_id()
    set_enabled(gid, body.enabled)
    if body.enabled and store.hosted():
        auto_importer.check_due(gid)   # no thread to wake there: check now, then the minute trigger checks
    elif body.enabled:
        auto_importer.check_now()   # don't wait 10 minutes for the first check
    return auto_importer.status(gid)


@router.get("/wcl/live")
def wcl_live_status():
    from app.services.live_import import live_imports
    return live_imports.status(guilds.current_id())


@router.post("/wcl/live")
def wcl_live_toggle(body: AutoImportRequest):
    """Live mode on/off for the guild the app shows (several guilds can be live at once)."""
    from app.services.live_import import live_imports
    gid = guilds.current_id()
    live_imports.set_enabled(gid, body.enabled)
    if body.enabled and store.hosted():
        live_imports.get(gid).hosted_step()   # no thread to wake there: look for tonight's log now
    return live_imports.status(gid)


class PullEndedRequest(BaseModel):
    difficulty: int          # WoW's combat-log difficulty id
    name: str = ""
    kill: bool = False


@router.post("/wcl/live/pull-ended")
def wcl_live_pull_ended(body: PullEndedRequest):
    """The installed app's combat-log watcher reports that a raid pull just ended
    (app/services/live_import.py): every guild in live mode looks for the pull on Warcraft Logs seconds
    later instead of at the next minute. Returns those guilds; the watcher then keeps asking the queue to run
    (POST /wcl/import/run) until the pull is there."""
    from app.services.combat_log import RAID_PULL_DIFFICULTIES
    from app.services.live_import import live_imports
    if body.difficulty not in RAID_PULL_DIFFICULTIES:
        return {"ok": False, "live": [], "detail": "Not a Heroic or Mythic raid pull."}
    from app.services.live_import import RETRY_AFTER_S
    return {"ok": True, "live": live_imports.pull_ended({"name": body.name, "kill": body.kill}),
            "retry_in": list(RETRY_AFTER_S)}   # seconds after the pull: when to ask the queue to run


@router.get("/wcl/import/status")
def wcl_import_status():
    return {"active": import_queue.active(), "jobs": import_queue.jobs(), "waitingForWcl": _waiting_for_wcl()}


# Hosted: how long one request of the page that waits for imports works on the queue before it answers (the
# page asks again at once). A job once started is finished in that request, so a request can last longer.
RUN_SECONDS = 100


@router.post("/wcl/import/run")
def wcl_import_run():
    """Asked by the page that waits for its imports (app/static/wcl-logs.js) where it used to ask for the
    status. Hosted, the request does the queue's work for a while and then answers as the status does; the
    desktop app's thread does the work and this only reports (app/services/import_queue.py)."""
    if store.hosted():
        from app.services.live_import import live_imports
        live_imports.check_due()     # a page open in the raid moves live mode on too, on any night; first,
    before = {(j["guild"], j["code"]): j["status"] for j in import_queue.jobs()}
    jobs = import_queue.run_for(RUN_SECONDS)     # so tonight's update joins this request's work
    # The pulls this request's work brought in: the installed app's log watcher stops asking once it has one.
    pulls = sum(j["new_pulls"] for j in jobs
                if j["status"] == "done" and before.get((j["guild"], j["code"])) != "done")
    return {"active": any(j["status"] in ("queued", "running") for j in jobs), "jobs": jobs,
            "waitingForWcl": _waiting_for_wcl(), "importedPulls": pulls}


@router.post("/wcl/import/finish")
def wcl_import_finish(request: Request):
    """Called by the UI once the queue is idle: turns the finished jobs into a flash
    message for the reloaded page and clears them. `reload` is false when only live-mode
    checks finished with nothing new (no pull yet, or no Mythic pull in the log yet)."""
    finished = import_queue.clear_finished()
    no_pulls = lambda j: j["status"] == "failed" and j["message"].startswith("No Heroic or Mythic boss fights")
    quiet = [j for j in finished if (j["live"] and ((j["status"] == "done" and not j["new_pulls"]) or no_pulls(j)))
             or (j.get("quiet_empty") and no_pulls(j))]
    finished = [j for j in finished if j not in quiet]
    done = [j for j in finished if j["status"] == "done"]
    failed = [j for j in finished if j["status"] == "failed"]
    shown = guilds.current_id()
    names = guilds.labels()
    who = lambda j: "" if j.get("guild", shown) == shown else f"{names.get(j['guild'], j['guild'])}: "   # another guild's job
    imported = [j for j in done if not j["update"]]
    if imported:
        listed = ", ".join(f"{who(j)}“{j['title']}”" for j in imported)
        flash(request, f"Imported {len(imported)} log{'s' if len(imported) != 1 else ''}: {listed}.", "success")
    for j in done:
        if j["update"]:
            flash(request, f"{who(j)}Updated “{j['title']}”: {j['message']}.", "success")
    for j in failed:
        flash(request, f"{who(j)}Import of “{j['title']}” failed: {j['message']}", "danger")
    return {"done": len(done), "failed": len(failed), "reload": bool(finished)}
