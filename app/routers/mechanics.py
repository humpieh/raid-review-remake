from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy import String, cast, func
from sqlalchemy.orm import Session

from app import difficulty
from app.database import get_db
from app.death_limit import DEFAULT_DEATH_LIMIT, counted_deaths, death_limit
from app.templating import templates
from app.dependencies import pop_flash
from app.mechanics import BOSS_MECHANICS, Mechanic, boss_order_key, hits_in_pulls
from app.models import Death, Fight, FightPlayer, Raider, Report, Tier

router = APIRouter()


# --- The pages as JSON (docs/api/): the Angular app shows the same pages ----------------------------------------------

def tier_data(t: Tier) -> dict:
    """A tier as the filter bar lists it (_ui.html filter_bar)."""
    return {"id": t.id, "name": t.name, "is_current": t.is_current}


def raider_data(r: Raider) -> dict:
    """A player as the pages name and link them (ui.player; "not counted for <role>s")."""
    return {"id": r.id, "name": r.name, "role": r.role, "class_name": r.class_name}


def mechanic_data(m: Mechanic) -> dict:
    """A mechanic as its column and chip show it. The definition behind it (app/mechanics.py: sources, roles,
    difficulties...) is a counting rule, not page data, and stays on the server."""
    return {"key": m.key, "label": m.label, "note": m.note}


def plain_data(value):
    """A page's context as data JSON can carry: rows and definitions through the *_data functions above, tuples
    as lists, datetimes and dates as ISO 8601, dict keys as strings. Anything else raises TypeError, so no ORM
    object, request or template helper reaches a JSON route unnoticed."""
    if isinstance(value, dict):
        for k in value:
            if not isinstance(k, (str, int)):
                raise TypeError(f"a dict key {k!r} isn't plain data")
        return {str(k): plain_data(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain_data(v) for v in value]
    if isinstance(value, Raider):
        return raider_data(value)
    if isinstance(value, Tier):
        return tier_data(value)
    if isinstance(value, Mechanic):
        return mechanic_data(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    raise TypeError(f"{type(value).__name__} isn't plain data")


def _mechanic_rows(db: Session, tier_id: int, boss: str, night: Optional[str] = None,
                   limit: int = DEFAULT_DEATH_LIMIT) -> list[dict]:
    """One row per (active) player in the boss's pulls this tier (or raid night):
    pulls played and hits per mechanic, counted as hits_in_pulls counts them (app/mechanics.py):
    like the rest of the app, events after a pull's limit-th death (the wipe limit) are ignored —
    the pull is lost by then."""
    fight_q = db.query(Fight.id).join(Report).filter(Report.tier_id == tier_id, Fight.boss_name == boss)
    if night:
        fight_q = fight_q.filter(cast(func.date(Report.report_date), String) == night)
    fight_ids = [fid for (fid,) in fight_q.all()]
    if not fight_ids:
        return []
    counted = hits_in_pulls(db, fight_ids, boss, limit, BOSS_MECHANICS.get(boss, []))
    pull_role, pulls = counted["pull_role"], counted["pulls"]
    hits, damage_by = counted["hits"], counted["damage_by"]
    blamed, twice, twice_damage = counted["blamed"], counted["twice"], counted["twice_damage"]

    raider_ids = set(pulls) | counted["event_raiders"]
    raiders = db.query(Raider).filter(Raider.id.in_(raider_ids), Raider.is_active == True).all()
    main_role = {r.id: r.role for r in raiders}
    mechanics = BOSS_MECHANICS.get(boss, [])

    def role_in(raider_id: int, fight_id: int):
        return pull_role.get((raider_id, fight_id)) or main_role.get(raider_id)

    def judged(raider_id: int, m, fight_id: int) -> bool:
        return (raider_id, m.key, fight_id) in blamed or role_in(raider_id, fight_id) not in m.exclude_roles

    fights_by_raider: dict[int, list[int]] = {}
    for raider_id, fight_id in pull_role:
        fights_by_raider.setdefault(raider_id, []).append(fight_id)

    rows = []
    for r in raiders:
        counts = {}
        for m in mechanics:
            their_fights = fights_by_raider.get(r.id)
            eligible = (any(judged(r.id, m, f) for f in their_fights)
                        if their_fights else r.role not in m.exclude_roles)
            # None = excluded role in every pull they played (shown as "—", left out of the total)
            counts[m.key] = hits.get((r.id, m.key), 0) if eligible else None
        n_pulls = pulls.get(r.id, 0)
        total = sum(n for n in counts.values() if n is not None) - twice.get(r.id, 0)
        dmg = counted["avoidable"].get(r.id, 0) - twice_damage.get(r.id, 0)
        rows.append({"raider": r, "pulls": n_pulls, "counts": counts, "total": total,
                     "per_pull": (total / n_pulls) if n_pulls else None,
                     "damage": dmg,
                     "damage_by": {m.key: damage_by.get((r.id, m.key), 0) for m in mechanics},
                     "damage_per_pull": (dmg / n_pulls) if n_pulls else None})
    rows.sort(key=lambda row: (-row["total"], row["raider"].name))
    return rows


def mechanics_context(db: Session, tier_id: Optional[int] = None, night: Optional[str] = None,
                      boss: Optional[str] = None, limit: int = DEFAULT_DEATH_LIMIT) -> dict:
    """What the Mechanics page shows: the template's context without `request` and the flash messages, and
    what GET /api/mechanics returns (as plain data). The session is the page's own (get_db): it sees the
    visitor's guild and the difficulty they are looking at, nothing else."""
    all_tiers = db.query(Tier).order_by(Tier.id).all()
    tier = (
        db.query(Tier).filter(Tier.id == tier_id).first()
        if tier_id else db.query(Tier).filter(Tier.is_current == True).first()
    )

    raid_nights: list[str] = []
    boss_names: list[str] = []
    if tier:
        raid_nights = [str(n) for (n,) in (
            db.query(func.date(Report.report_date)).filter(Report.tier_id == tier.id)
            .distinct().order_by(func.date(Report.report_date).desc()).all()
        )]
        first_pull = (
            db.query(Fight.boss_name, func.min(Report.report_date), func.min(Fight.start_time_ms))
            .join(Report)
            .filter(Report.tier_id == tier.id)
        )
        if difficulty.shown(db):
            first_pull = first_pull.filter(Fight.difficulty == difficulty.shown(db))
        if night:
            first_pull = first_pull.filter(cast(func.date(Report.report_date), String) == night)
        first_pull = (first_pull.group_by(Fight.boss_name)
                      .order_by(func.min(Report.report_date), func.min(Fight.start_time_ms)).all())
        # Only bosses with mechanics defined in app/mechanics.py.
        boss_names = sorted((name for name, _, _ in first_pull if BOSS_MECHANICS.get(name)), key=boss_order_key)

    selected_boss = boss if boss in boss_names else ""
    # One section per boss: just the selected one, or every boss (raid order) for "All bosses".
    sections = []
    for b in ([selected_boss] if selected_boss else boss_names):
        rows = _mechanic_rows(db, tier.id, b, night, limit)
        sections.append({
            "boss": b, "mechanics": BOSS_MECHANICS[b], "rows": rows,
            # Per-mechanic totals for the collapsed card header.
            "totals": {m.key: sum(r["counts"][m.key] or 0 for r in rows) for m in BOSS_MECHANICS[b]},
        })
    return {
        "all_tiers": all_tiers,
        "selected_tier_id": tier.id if tier else None,
        "raid_nights": raid_nights,
        "selected_night": night or "",
        "boss_names": boss_names,
        "selected_boss": selected_boss,
        "sections": sections,
    }


@router.get("/mechanics", response_class=HTMLResponse)
def mechanics_page(
    request: Request,
    tier_id: Optional[int] = Query(default=None),
    night: Optional[str] = Query(default=None),
    boss: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    limit: int = Depends(death_limit),
):
    return templates.TemplateResponse(request, "mechanics.html", {
        "request": request,
        "flash_messages": pop_flash(request),
        **mechanics_context(db, tier_id, night, boss, limit),
    })


@router.get("/api/mechanics")
def mechanics_json(
    tier_id: Optional[int] = Query(default=None),
    night: Optional[str] = Query(default=None),
    boss: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    limit: int = Depends(death_limit),
):
    """The Mechanics page's data as JSON for the Angular app: the page's context as plain data (docs/api/mechanics.md)."""
    return JSONResponse(plain_data(mechanics_context(db, tier_id, night, boss, limit)))
