"""The sidebar's guild dropdown (owner, 2026-11-09): switch the guild the whole app shows, add a guild from one of
its logs (imports its logs in that raid), rename the label, delete a guild, and each guild's character renames.
GET /api/context (docs/api/context.md) gives the Angular app (web/) what every page's sidebar and filter bar are
built from, as JSON."""
import logging
import os
import shutil
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import difficulty, guilds, store
from app.config import DATA_DIR, settings
from app.services import wcl_auth
from app.services.wcl_auth import TOKEN_URL
from app.templating import templates
from app.database import dispose, get_db, session_for
from app.dependencies import flash, front_path
from app.models import RaiderRename, Report, Tier
from app.services.import_queue import import_queue
from app.services.ingestion import _extract_code
from app.services.raider_names import merge_renamed
from app.services.wcl import WCLRateLimited

logger = logging.getLogger(__name__)
router = APIRouter()


def guild_nav() -> dict:
    """The dropdown: the shown guild and every tracked one (with its live / auto-import state)."""
    from app.services.live_import import live_imports   # lazy: it imports the queue
    names = guilds.labels()
    live = live_imports.live_ids()   # from memory, or hosted from the storage (app/services/live_import.py)
    current = guilds.current_id()
    return {"current": current, "label": names.get(current, current) or "No guild",
            "guilds": [{"id": g.id, "label": names[g.id], "server": g.server, "region": g.region.upper(),
                        "wcl_id": g.wcl_id,   # the guild's id on Warcraft Logs: its page there is /guild/id/<id>
                        "live": g.id in live, "auto": g.auto_import} for g in guilds.all_guilds()]}


def context_data(db: Optional[Session], officer: Optional[dict] = None) -> dict:
    """What every page's sidebar and filter bar are built from (base.html, _ui.html's filter_bar), as plain
    data: GET /api/context returns it (docs/api/context.md). db is the visitor's session (get_db), with which the
    difficulty switch counts the pulls of the guild and tier they look at; without one (no guild is shown) there
    is nothing to count or to list. officer is the signed-in hosted officer (or None on the desktop app)."""
    nav = guild_nav()
    # The filter bar's Tier dropdown on every page: every tier, by id.
    tiers = ([{"id": t.id, "name": t.name, "wcl_zone_id": t.wcl_zone_id, "is_current": bool(t.is_current)}
              for t in db.query(Tier).order_by(Tier.id)]
             if db is not None else [])
    return {
        "guild": {"id": nav["current"], "label": nav["label"]} if nav["current"] else None,
        "guilds": nav["guilds"],
        "difficulty": difficulty.nav(db),
        "tiers": tiers,
        "officer": ({"username": officer["username"], "is_admin": bool(officer.get("is_admin"))}
                    if officer else None),
    }


@router.get("/api/context")
def context_json(request: Request, db: Session = Depends(get_db)):
    """GET /api/context: the data of every page's sidebar and filter bar as JSON, for the Angular app's shell,
    from the visitor's own session (get_db). docs/api/context.md."""
    return JSONResponse(context_data(db, getattr(request.state, "officer", None)))


@router.get("/welcome", response_class=HTMLResponse)
def welcome(request: Request):
    """First run: no guild tracked yet (main.py sends every page here until one is added)."""
    if guilds.all_guilds():
        return RedirectResponse(url=front_path(), status_code=302)
    return templates.TemplateResponse(request, "welcome.html", {
        "has_credentials": bool(settings.wcl_client_id and settings.wcl_client_secret), "port": settings.port,
        # A log that is unlisted or private on Warcraft Logs can only be read as the signed-in user, so the
        # first guild needs the sign-in offered here already (the Ingest dropdown comes with a guild).
        "signed_in": bool(wcl_auth.get_user_token()), "hosted": store.hosted()})


class CredentialsRequest(BaseModel):
    client_id: str
    client_secret: str


def _save_credentials(client_id: str, client_secret: str) -> None:
    """Writes the WCL client into the data folder's .env (other lines kept) and uses it at once."""
    env = DATA_DIR / ".env"
    keep = [ln for ln in (env.read_text(encoding="utf-8").splitlines() if env.exists() else [])
            if not ln.strip().upper().startswith(("WCL_CLIENT_ID=", "WCL_CLIENT_SECRET="))]
    env.write_text("\n".join([*keep, f"WCL_CLIENT_ID={client_id}", f"WCL_CLIENT_SECRET={client_secret}"]) + "\n",
                   encoding="utf-8")
    settings.wcl_client_id, settings.wcl_client_secret = client_id, client_secret


@router.post("/settings/wcl-client")
def set_wcl_client(body: CredentialsRequest):
    """First run: the user's own WCL API client, checked against WCL before it's saved.
    A hosted deployment gets its client from the host (environment variables), so it can't be replaced here."""
    if os.environ.get("WCL_CLIENT_SECRET"):
        raise HTTPException(status_code=403, detail="The Warcraft Logs client is configured by the host.")
    client_id, client_secret = body.client_id.strip(), body.client_secret.strip()
    if not client_id or not client_secret:
        raise HTTPException(status_code=400, detail="Fill in both the client ID and the client secret.")
    try:
        resp = httpx.post(TOKEN_URL, data={"grant_type": "client_credentials"},
                          auth=(client_id, client_secret), timeout=30)
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Couldn't reach Warcraft Logs. Check your internet connection.")
    if resp.status_code in (400, 401):
        raise HTTPException(status_code=400, detail="Warcraft Logs didn't accept that client ID and secret.")
    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail=f"Warcraft Logs answered HTTP {resp.status_code}. Try again.")
    _save_credentials(client_id, client_secret)
    return {"ok": True}


class SelectRequest(BaseModel):
    id: str


@router.post("/guilds/select")
def select_guild(body: SelectRequest, request: Request):
    try:
        guilds.select(body.id, request.session)   # hosted: this visitor's choice, not everyone's
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return {"ok": True}


class AddRequest(BaseModel):
    url: str


def _queue_tier(g: guilds.Guild, pasted: str, zone_id) -> int:
    """Queue the guild's logs in the pasted log's raid (its current tier), oldest first. Logs without a Mythic
    pull (Heroic nights, trash) are skipped quietly. Returns how many were queued."""
    from app.services.guild_logs import tier_reports
    codes, titles = [], {}
    if g.wcl_id and zone_id:
        try:
            for r in tier_reports(g.wcl_id, zone_id):
                codes.append(r["code"])
                titles[r["code"]] = r.get("title") or r["code"]
        except httpx.HTTPError:
            logger.exception("Listing %s's logs failed; importing the pasted one only", g.id)
    if pasted not in codes:
        codes.append(pasted)
    with session_for(g.id) as db:
        imported = {c for (c,) in db.query(Report.wcl_code)}
    n = 0
    for code in codes:
        if code in imported:
            continue
        import_queue.enqueue(code, titles.get(code, code), guild=g.id, quiet_empty=code != pasted)
        n += 1
    return n


@router.post("/guilds/add")
def add_guild(body: AddRequest, request: Request):
    """Paste one of a guild's logs: the guild comes from the log on WCL. A new guild gets its own database and
    its logs in that raid are queued; a tracked guild is switched to (and the log queued if it's new)."""
    from app.db_setup import prepare_guild
    from app.services.guild_logs import report_guild
    try:
        code = _extract_code(body.url.strip())
    except Exception:
        raise HTTPException(status_code=400, detail="That isn't a Warcraft Logs report link.")
    try:
        info = report_guild(code)
    except WCLRateLimited as waiting:
        raise HTTPException(status_code=429, detail=f"{waiting} Then add the guild.")   # hosted
    except (httpx.HTTPError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=f"Couldn't read that log on Warcraft Logs ({exc}).")
    if not info:
        raise HTTPException(status_code=404, detail="Warcraft Logs has no such log (or it's private).")
    wg = info.get("guild")
    if not wg:
        raise HTTPException(status_code=400, detail="That's a personal log: it has no guild on Warcraft Logs.")
    server = wg.get("server") or {}
    region = ((server.get("region") or {}).get("slug") or "").lower()
    g = guilds.find(wcl_id=wg["id"], name=wg["name"], server_slug=server.get("slug") or "", region=region)
    zone_id = (info.get("zone") or {}).get("id")
    new = g is None
    if new:
        g = guilds.add(wg["name"], server=server.get("name") or "", server_slug=server.get("slug") or "",
                       region=region, wcl_id=wg["id"], zone_id=zone_id)
        prepare_guild(g.id)
        queued = _queue_tier(g, code, zone_id)
    else:
        with session_for(g.id) as db:
            have = db.query(Report.id).filter(Report.wcl_code == code).first() is not None
        queued = 0 if have else 1
        if not have:
            import_queue.enqueue(code, info.get("title") or code, guild=g.id)
    guilds.select(g.id, request.session)
    label = guilds.label(g.id)
    if new:
        flash(request, f"Added {label}: {queued} log{'s' if queued != 1 else ''} from "
                       f"{(info.get('zone') or {}).get('name') or 'that raid'} queued.", "success")
    else:
        flash(request, f"{label} is already tracked" + (": the log is queued." if queued else "."), "info")
    return {"guild": g.id, "label": label, "new": new, "queued": queued}


class LabelRequest(BaseModel):
    label: str


@router.post("/guilds/label")
def set_label(body: LabelRequest):
    """The shown guild's label in the dropdown (empty = its name)."""
    guilds.update(guilds.current_id(), label=body.label.strip()[:40])
    return {"label": guilds.label(guilds.current_id())}


@router.post("/guilds/{guild_id}/delete")
def delete_guild(guild_id: str, request: Request):
    """Delete a guild and its database."""
    from app.routers.wcl import _reports_cache
    from app.services.live_import import live_imports
    g = guilds.get(guild_id)
    if g is None:
        raise HTTPException(status_code=404, detail="Unknown guild.")
    if import_queue.active(guild_id):
        raise HTTPException(status_code=409, detail="An import for this guild is still running.")
    label = guilds.label(guild_id)
    live_imports.forget(guild_id)
    guilds.remove(guild_id)
    _reports_cache.pop(guild_id, None)
    dispose(guild_id)
    try:
        if store.hosted():
            store.drop_schema(guild_id)   # the guild's tables (and its cached Warcraft Logs responses went with its row)
        else:
            if g.db_file and g.db_path:   # a database outside the guild's folder (an older install)
                for suffix in ("", "-wal", "-shm"):
                    g.db_path.with_name(g.db_path.name + suffix).unlink(missing_ok=True)
            shutil.rmtree(g.folder, ignore_errors=not g.folder.exists())
    except OSError:
        logger.exception("Deleting %s failed", g.folder)
        flash(request, f"Deleted {label}, but its folder couldn't be removed ({g.folder}).", "warning")
    except Exception:
        logger.exception("Deleting %s's tables on the hosted database failed", guild_id)
        flash(request, f"Deleted {label}, but its tables on the hosted database couldn't be removed.", "warning")
    else:
        flash(request, f"Deleted {label} and its data.", "success")
    return {"ok": True}


class RenameRequest(BaseModel):
    old_name: str
    new_name: str = ""


@router.get("/guilds/renames")
def list_renames():
    with session_for(guilds.current_id()) as db:
        return {"renames": [{"old_name": r.old_name, "new_name": r.new_name}
                            for r in db.query(RaiderRename).order_by(RaiderRename.old_name)]}


@router.post("/guilds/renames")
def add_rename(body: RenameRequest):
    """One player under two names: the old name's data is filed under the new one (now, and on every import)."""
    old, new = body.old_name.strip(), body.new_name.strip()
    if not old or not new or old.lower() == new.lower():
        raise HTTPException(status_code=400, detail="Give an old and a different new character name.")
    with session_for(guilds.current_id()) as db:
        if db.query(RaiderRename).filter(RaiderRename.old_name == new).first():
            raise HTTPException(status_code=400, detail=f"{new} is itself renamed: use its current name.")
        row = db.query(RaiderRename).filter(RaiderRename.old_name == old).first()
        if row:
            row.new_name = new
        else:
            db.add(RaiderRename(old_name=old, new_name=new))
        db.query(RaiderRename).filter(RaiderRename.new_name == old).update({"new_name": new})   # chains
        db.commit()
        merge_renamed(db)
    return list_renames()


@router.post("/guilds/renames/remove")
def delete_rename(body: RenameRequest):
    """Forget a rename. Data already filed under the new name stays there (a re-import would split it again)."""
    with session_for(guilds.current_id()) as db:
        db.query(RaiderRename).filter(RaiderRename.old_name == body.old_name.strip()).delete()
        db.commit()
    return list_renames()
