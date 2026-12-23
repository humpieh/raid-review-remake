"""Raider page, Improve tab: start an analysis (on request only) and read its state / result."""
import json
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import guilds, store
from app.database import get_db
from statistics import median
from typing import Optional

from app.models import Fight, FightPlayer, ImproveAnalysis, KillParse, Report, Tier
from app.services.improve import improve_queue
from app.templating import templates

router = APIRouter()
logger = logging.getLogger(__name__)


def _kill_parse(db: Session, raider_id: int, boss: str) -> dict:
    """Their Warcraft Logs parse on this boss's kills (current tier): median and kill count. Local data only."""
    tier = db.query(Tier).filter(Tier.is_current == True).first()
    if not tier:
        return {}
    parses = [p for (p,) in db.query(KillParse.parse_pct).join(Fight, Fight.id == KillParse.fight_id).join(Report)
              .filter(KillParse.raider_id == raider_id, Report.tier_id == tier.id, Fight.boss_name == boss)]
    return {"median": median(parses), "kills": len(parses)} if parses else {}


def _stored(db: Session, raider_id: int, boss: str) -> Optional[ImproveAnalysis]:
    """The analysis stored for this raider + boss, after the hosted cut-off check: hosted, an analysis
    silent on its progress for longer than its lease was cut off with its request, so it's marked failed
    here (fail_cut_off) before it's read."""
    if store.hosted():
        improve_queue.fail_cut_off(db)
    return db.query(ImproveAnalysis).filter_by(raider_id=raider_id, boss_name=boss).first()


def _new_pulls(db: Session, raider_id: int, boss: str, row: ImproveAnalysis) -> int:
    """Their pulls on this boss stored since the analysis ran (last_fight_id), in the shown difficulty."""
    return (db.query(func.count(FightPlayer.id)).join(Fight, Fight.id == FightPlayer.fight_id)
            .filter(FightPlayer.raider_id == raider_id, Fight.boss_name == boss,
                    Fight.id > (row.last_fight_id or 0)).scalar())


def _state(request: Request, db: Session, raider_id: int, boss: str) -> dict:
    """What the tab shows for this raider + boss — read from the database only (no WCL calls)."""
    row = _stored(db, raider_id, boss)
    if not row:
        return {"status": "none"}
    out = {"status": row.status, "message": row.message, "updated_at": row.updated_at.isoformat(timespec="minutes")}
    if store.hosted() and row.status == "queued" and improve_queue.free_to_start(db):
        out["start"] = True      # nothing runs an analysis by itself when hosted: the page asks for it
    if row.result:
        new_pulls = _new_pulls(db, raider_id, boss, row)
        out["new_pulls"] = new_pulls
        try:
            out["html"] = templates.get_template("_improve.html").render(
                r=json.loads(row.result), updated_at=row.updated_at.replace(tzinfo=timezone.utc).astimezone(),   # stored UTC; shown local
                new_pulls=new_pulls, parse=_kill_parse(db, raider_id, boss), request=request)
        except Exception:
            # A result saved by an older version of the analysis (its shape changed since): offer Update, not an error page.
            logger.warning("Improve result of raider %s on %s can't be shown (older format)", raider_id, boss, exc_info=True)
            out["html"] = ('<div class="rr-empty">This result was saved by an older version of the analysis. '
                           '<button type="button" class="btn btn-sm btn-outline-secondary ms-2 js-improve-update">Update</button></div>')
    return out


@router.get("/raiders/{raider_id}/improve")
def improve_state(raider_id: int, boss: str, request: Request, db: Session = Depends(get_db)):
    return _state(request, db, raider_id, boss)


class StartRequest(BaseModel):
    boss: str


@router.post("/raiders/{raider_id}/improve")
def improve_start(raider_id: int, body: StartRequest, request: Request, db: Session = Depends(get_db)):
    """Start (or Update) the analysis of this raider on this boss, in the background. Hosted, where nothing
    runs in the background, the analysis runs in this request (app/services/improve.py, run_if_free)."""
    row = improve_queue.enqueue(db, raider_id, body.boss, guilds.current_id())
    if store.hosted() and row.status == "queued":
        improve_queue.run_if_free(guilds.current_id(), raider_id, body.boss)
        db.expire_all()          # it ran on a session of its own: read what it wrote
    return _state(request, db, raider_id, body.boss)


def _utc_iso(dt: datetime) -> str:
    """A stored time as ISO 8601 with its zone. They're stored in UTC without one (datetime.utcnow);
    a browser would read a bare local time into the visitor's own zone, so the zone is always said."""
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).isoformat(timespec="seconds")


@router.get("/api/raiders/{raider_id}/improve/result")
def improve_result(raider_id: int, boss: str, db: Session = Depends(get_db)):
    """The analysis of this raider on this boss as JSON, for a client that renders it itself (the page's
    tab reads GET /raiders/{raider_id}/improve for rendered HTML). The stored analysis (ImproveAnalysis
    .result) as it was saved, with its state — or {"status": "none"} when none was ever asked for. Reads
    the database only: it starts nothing (POST /raiders/{raider_id}/improve does)."""
    row = _stored(db, raider_id, boss)
    if not row:
        return {"status": "none"}
    out = {"status": row.status, "message": row.message, "updated_at": _utc_iso(row.updated_at), "new_pulls": None}
    if row.result:
        out["new_pulls"] = _new_pulls(db, raider_id, boss, row)
    if row.status == "done":
        try:
            out["result"] = json.loads(row.result)
        except (TypeError, ValueError):
            # Shouldn't be: run_analysis stores JSON. None says "nothing to show" (offer Update), not an error.
            logger.warning("Improve result of raider %s on %s isn't JSON", raider_id, boss, exc_info=True)
            out["result"] = None
    return out
