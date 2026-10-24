"""Raider page, Improve tab: start an analysis (on request only) and read its state / result."""
import json
from datetime import timezone

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from statistics import median

from app.models import Death, Fight, FightPlayer, ImproveAnalysis, KillParse, Report, Tier, WipeBlame
from app.routers.mechanics import _mechanic_rows
from app.services.improve import improve_queue
from app.templating import templates

router = APIRouter()


HIGH_COST = 1.5      # a cost at least this many times the raid's average is highlighted


def _raid_cost(db: Session, raider_id: int, boss: str) -> dict:
    """What their play costs the raid on this boss (current tier), next to their parse — the owner's worry
    (2026-10-24) that a high parse can come at the raid's expense. Local data only, no WCL calls."""
    tier = db.query(Tier).filter(Tier.is_current == True).first()
    if not tier:
        return {}
    fights = {fid: kill for fid, kill in db.query(Fight.id, Fight.is_kill).join(Report)
              .filter(Report.tier_id == tier.id, Fight.boss_name == boss)}
    if not fights:
        return {}
    players = db.query(FightPlayer.raider_id, FightPlayer.fight_id).filter(FightPlayer.fight_id.in_(fights)).all()
    wipe_pulls, pulls = {}, {}
    for rid, fid in players:
        pulls[rid] = pulls.get(rid, 0) + 1
        if not fights[fid]:
            wipe_pulls[rid] = wipe_pulls.get(rid, 0) + 1
    deaths = dict(db.query(Death.raider_id, func.count(Death.id))
                  .filter(Death.fight_id.in_(fights), Death.is_wipe_wipe == False, Death.fight_id.in_([f for f, k in fights.items() if not k]))
                  .group_by(Death.raider_id).all())
    caused = dict(db.query(WipeBlame.raider_id, func.count(WipeBlame.id)).filter(WipeBlame.fight_id.in_(fights))
                  .group_by(WipeBlame.raider_id).all())
    hits = {row["raider"].id: row["per_pull"] for row in _mechanic_rows(db, tier.id, boss) if row["per_pull"] is not None}
    rate = lambda counts, base: {rid: counts.get(rid, 0) / n for rid, n in base.items() if n}
    death_rate, caused_rate = rate(deaths, wipe_pulls), rate(caused, wipe_pulls)

    def line(label, values, digits, note):
        mine = values.get(raider_id)
        avg = sum(values.values()) / len(values) if values else None
        return {"label": label, "mine": mine, "avg": avg, "digits": digits, "note": note,
                "high": mine is not None and avg is not None and avg > 0 and mine >= HIGH_COST * avg}
    parses = [p for (p,) in db.query(KillParse.parse_pct).join(Fight, Fight.id == KillParse.fight_id)
              .filter(KillParse.raider_id == raider_id, KillParse.fight_id.in_(fights))]
    return {"boss": boss, "pulls": pulls.get(raider_id, 0), "parse": median(parses) if parses else None, "kills": len(parses),
            "lines": [line("Deaths per wipe pull", death_rate, 2, "first 2 deaths of a pull, wipe-wipes left out"),
                      line("Avoidable hits per pull", hits, 2, "the Mechanics page's count"),
                      line("Wipes caused per wipe pull", caused_rate, 3, "pulls lost to something they caused (wipe triggers)")]}


def _state(request: Request, db: Session, raider_id: int, boss: str) -> dict:
    """What the tab shows for this raider + boss — read from the database only (no WCL calls)."""
    row = db.query(ImproveAnalysis).filter_by(raider_id=raider_id, boss_name=boss).first()
    if not row:
        return {"status": "none"}
    out = {"status": row.status, "message": row.message, "updated_at": row.updated_at.isoformat(timespec="minutes")}
    if row.result:
        new_pulls = (db.query(func.count(FightPlayer.id)).join(Fight, Fight.id == FightPlayer.fight_id)
                     .filter(FightPlayer.raider_id == raider_id, Fight.boss_name == boss,
                             Fight.id > (row.last_fight_id or 0)).scalar())
        out["new_pulls"] = new_pulls
        out["html"] = templates.get_template("_improve.html").render(
            r=json.loads(row.result), updated_at=row.updated_at.replace(tzinfo=timezone.utc).astimezone(),   # stored UTC; shown local
            new_pulls=new_pulls, cost=_raid_cost(db, raider_id, boss), request=request)
    return out


@router.get("/raiders/{raider_id}/improve")
def improve_state(raider_id: int, boss: str, request: Request, db: Session = Depends(get_db)):
    return _state(request, db, raider_id, boss)


class StartRequest(BaseModel):
    boss: str


@router.post("/raiders/{raider_id}/improve")
def improve_start(raider_id: int, body: StartRequest, request: Request, db: Session = Depends(get_db)):
    """Start (or Update) the analysis of this raider on this boss, in the background."""
    improve_queue.enqueue(db, raider_id, body.boss)
    return _state(request, db, raider_id, body.boss)
