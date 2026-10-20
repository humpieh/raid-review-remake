from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import APP_DIR
from app.database import get_db
from app.dependencies import pop_flash
from app.mechanics import BOSS_MECHANICS, count_hits
from app.models import Death, Fight, FightPlayer, MechanicEvent, Raider, Report, Tier

router = APIRouter()
templates = Jinja2Templates(directory=APP_DIR / "templates")


def _mechanic_rows(db: Session, tier_id: int, boss: str) -> list[dict]:
    """One row per (active) player in the boss's pulls this tier: pulls played and
    hits per mechanic. Like the rest of the app, events after a pull's 2nd death
    are ignored — the pull is lost by then."""
    fight_ids = [fid for (fid,) in db.query(Fight.id).join(Report)
                 .filter(Report.tier_id == tier_id, Fight.boss_name == boss).all()]
    if not fight_ids:
        return []
    cutoff = dict(db.query(Death.fight_id, Death.time_ms)
                  .filter(Death.fight_id.in_(fight_ids), Death.death_order == 2).all())

    pulls = dict(db.query(FightPlayer.raider_id, func.count(FightPlayer.fight_id))
                 .filter(FightPlayer.fight_id.in_(fight_ids))
                 .group_by(FightPlayer.raider_id).all())

    times: dict[tuple, list[int]] = {}   # (raider, mechanic, fight) -> event times
    for raider_id, mechanic, fight_id, t in (
        db.query(MechanicEvent.raider_id, MechanicEvent.mechanic, MechanicEvent.fight_id, MechanicEvent.time_ms)
        .filter(MechanicEvent.fight_id.in_(fight_ids)).all()
    ):
        if t <= cutoff.get(fight_id, float("inf")):
            times.setdefault((raider_id, mechanic, fight_id), []).append(t)
    hits: dict[tuple, int] = {}
    for (raider_id, mechanic, _), ts in times.items():
        hits[(raider_id, mechanic)] = hits.get((raider_id, mechanic), 0) + count_hits(ts)

    raider_ids = set(pulls) | {rid for rid, _ in hits}
    raiders = db.query(Raider).filter(Raider.id.in_(raider_ids), Raider.is_active == True).all()
    mechanics = BOSS_MECHANICS.get(boss, [])
    rows = []
    for r in raiders:
        # None = not counted for this player's role (shown as "—", left out of the total)
        counts = {m.key: None if r.role in m.exclude_roles else hits.get((r.id, m.key), 0) for m in mechanics}
        rows.append({"raider": r, "pulls": pulls.get(r.id, 0), "counts": counts,
                     "total": sum(n for n in counts.values() if n is not None)})
    rows.sort(key=lambda row: (-row["total"], row["raider"].name))
    return rows


@router.get("/mechanics", response_class=HTMLResponse)
def mechanics_page(
    request: Request,
    tier_id: Optional[int] = Query(default=None),
    boss: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    all_tiers = db.query(Tier).order_by(Tier.id).all()
    tier = (
        db.query(Tier).filter(Tier.id == tier_id).first()
        if tier_id else db.query(Tier).filter(Tier.is_current == True).first()
    )

    boss_names: list[str] = []
    if tier:
        # Raid order ≈ the order bosses were first pulled this tier.
        first_pull = (
            db.query(Fight.boss_name, func.min(Report.report_date), func.min(Fight.start_time_ms))
            .join(Report)
            .filter(Report.tier_id == tier.id)
            .group_by(Fight.boss_name)
            .order_by(func.min(Report.report_date), func.min(Fight.start_time_ms))
            .all()
        )
        boss_names = [name for name, _, _ in first_pull]

    selected_boss = boss if boss in boss_names else ""
    return templates.TemplateResponse(request, "mechanics.html", {
        "request": request,
        "flash_messages": pop_flash(request),
        "all_tiers": all_tiers,
        "selected_tier_id": tier.id if tier else None,
        "boss_names": boss_names,
        "selected_boss": selected_boss,
        "mechanics": BOSS_MECHANICS.get(selected_boss, []),
        "rows": _mechanic_rows(db, tier.id, selected_boss) if selected_boss else [],
    })
