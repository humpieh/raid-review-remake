"""Attendance: pulls each raider was in, per raid night (from fight_players)."""
from collections import defaultdict
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import pop_flash
from app.models import Fight, FightPlayer, Raider, Report, Tier
from app.templating import templates

router = APIRouter()


def attendance(db: Session, tier_id: int, night: Optional[str] = None, boss: Optional[str] = None) -> dict:
    def scoped(q):
        q = q.filter(Report.tier_id == tier_id)
        if night:
            q = q.filter(func.date(Report.report_date) == night)
        if boss:
            q = q.filter(Fight.boss_name == boss)
        return q

    pulls_per_night = dict(scoped(db.query(func.date(Report.report_date), func.count(Fight.id)).join(Report))
                           .group_by(func.date(Report.report_date)).all())
    nights = sorted(str(n) for n in pulls_per_night)
    played = scoped(db.query(FightPlayer.raider_id, func.date(Report.report_date), func.count(FightPlayer.id))
                    .join(Fight, FightPlayer.fight_id == Fight.id).join(Report, Fight.report_id == Report.id)) \
        .group_by(FightPlayer.raider_id, func.date(Report.report_date)).all()
    by_raider: dict[int, dict[str, int]] = defaultdict(dict)
    for rid, n, cnt in played:
        by_raider[rid][str(n)] = cnt
    total_pulls = sum(pulls_per_night.values())
    raiders = db.query(Raider).filter(Raider.id.in_(by_raider), Raider.is_active == True).all()
    rows = []
    for r in raiders:
        cells = {n: by_raider[r.id].get(n, 0) for n in nights}
        pulls = sum(cells.values())
        rows.append({"raider": r, "cells": cells, "nights": sum(1 for v in cells.values() if v), "pulls": pulls,
                     "share": pulls / total_pulls if total_pulls else 0})
    rows.sort(key=lambda x: (-x["pulls"], x["raider"].name))
    return {"nights": nights, "night_pulls": {str(k): v for k, v in pulls_per_night.items()},
            "rows": rows, "total_pulls": total_pulls}


@router.get("/attendance", response_class=HTMLResponse)
def attendance_page(
    request: Request,
    tier_id: Optional[int] = Query(default=None),
    night: Optional[str] = Query(default=None),
    boss: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    all_tiers = db.query(Tier).order_by(Tier.id).all()
    tier = (db.query(Tier).filter(Tier.id == tier_id).first() if tier_id
            else db.query(Tier).filter(Tier.is_current == True).first())
    raid_nights, boss_names, data = [], [], {"nights": [], "rows": [], "night_pulls": {}, "total_pulls": 0}
    if tier:
        raid_nights = [str(n) for (n,) in db.query(func.date(Report.report_date)).filter(Report.tier_id == tier.id)
                       .distinct().order_by(func.date(Report.report_date).desc()).all()]
        bq = db.query(Fight.boss_name).join(Report).filter(Report.tier_id == tier.id)
        if night:
            bq = bq.filter(func.date(Report.report_date) == night)
        boss_names = [b for (b,) in bq.distinct().order_by(Fight.boss_name).all()]
        data = attendance(db, tier.id, night, boss if boss in boss_names else None)
    return templates.TemplateResponse(request, "attendance.html", {
        "request": request,
        "flash_messages": pop_flash(request),
        "all_tiers": all_tiers,
        "selected_tier_id": tier.id if tier else None,
        "raid_nights": raid_nights,
        "selected_night": night or "",
        "boss_names": boss_names,
        "selected_boss": boss if boss in boss_names else "",
        **data,
    })
