"""The sidebar's guild dropdown (owner, 2026-11-09): switch the guild the whole app shows, add a guild from one of
its logs (imports its logs in that raid), rename the label, delete a guild, and each guild's character renames."""
import logging
import shutil

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app import guilds
from app.database import dispose, session_for
from app.dependencies import flash
from app.models import RaiderRename, Report
from app.services.import_queue import import_queue
from app.services.ingestion import _extract_code
from app.services.raider_names import merge_renamed

logger = logging.getLogger(__name__)
router = APIRouter()


def guild_nav() -> dict:
    """The dropdown: the shown guild and every tracked one (with its live / auto-import state)."""
    from app.services.live_import import live_imports   # lazy: it imports the queue
    names = guilds.labels()
    live = {i.guild for i in live_imports.live()}
    current = guilds.current_id()
    return {"current": current, "label": names.get(current, current), "is_default": current == guilds.DEFAULT_ID,
            "guilds": [{"id": g.id, "label": names[g.id], "server": g.server, "region": g.region.upper(),
                        "live": g.id in live, "auto": g.auto_import} for g in guilds.all_guilds()]}


class SelectRequest(BaseModel):
    id: str


@router.post("/guilds/select")
def select_guild(body: SelectRequest):
    try:
        guilds.select(body.id)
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
    default = guilds.get(guilds.DEFAULT_ID)
    if g is None and default.wcl_id is None and default.name.lower() == wg["name"].lower():
        g = guilds.update(default.id, wcl_id=wg["id"])   # MyGuild before its WCL id was looked up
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
    guilds.select(g.id)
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
    """Delete a guild and its database (not MyGuild)."""
    from app.routers.wcl import _reports_cache
    from app.services.live_import import live_imports
    g = guilds.get(guild_id)
    if g is None:
        raise HTTPException(status_code=404, detail="Unknown guild.")
    if g.is_default:
        raise HTTPException(status_code=400, detail="MyGuild can't be deleted.")
    if import_queue.active(guild_id):
        raise HTTPException(status_code=409, detail="An import for this guild is still running.")
    label = guilds.label(guild_id)
    live_imports.forget(guild_id)
    guilds.remove(guild_id)
    _reports_cache.pop(guild_id, None)
    dispose(guild_id)
    try:
        shutil.rmtree(g.folder)
    except OSError:
        logger.exception("Deleting %s failed", g.folder)
        flash(request, f"Deleted {label}, but its folder couldn't be removed ({g.folder}).", "warning")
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
