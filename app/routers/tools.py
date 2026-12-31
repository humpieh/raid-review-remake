from collections import Counter, defaultdict
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import String, case, cast, func
from sqlalchemy.orm import Session

from app.database import get_db
from app.death_limit import DEFAULT_DEATH_LIMIT, counted_casts, death_limit
from app.templating import templates
from app.dependencies import pop_flash
from app.mechanics import boss_order_key
from app.models import CastEvent, Fight, FightPlayer, Raider, Report, Tier, UtilityEvent
from app.routers.raiders import _tier_data

router = APIRouter()


def _utility_rows(db: Session, tier_id: int, night: Optional[str], boss: Optional[str],
                  pulls_played: dict[int, int]) -> list[dict]:
    """Interrupts and dispels per raider (whole pulls — these are good plays, not failures)."""
    q = (db.query(UtilityEvent.raider_id, UtilityEvent.kind, UtilityEvent.target_name)
         .join(Fight, UtilityEvent.fight_id == Fight.id).join(Report, Fight.report_id == Report.id)
         .filter(Report.tier_id == tier_id))
    if night:
        q = q.filter(cast(func.date(Report.report_date), String) == night)
    if boss:
        q = q.filter(Fight.boss_name == boss)
    counts: dict[int, Counter] = defaultdict(Counter)
    targets: dict[tuple, Counter] = defaultdict(Counter)
    for raider_id, kind, target in q.all():
        counts[raider_id][kind] += 1
        targets[(raider_id, kind)][target or "Unknown"] += 1
    raiders = {r.id: {"id": r.id, "name": r.name, "class_name": r.class_name, "role": r.role}
               for r in db.query(Raider).filter(Raider.id.in_(counts), Raider.is_active == True)}
    rows = []
    for rid, c in counts.items():
        if rid not in raiders:
            continue
        n = pulls_played.get(rid) or 0
        top = lambda kind: [f"{name} ×{cnt}" for name, cnt in targets[(rid, kind)].most_common(3)]
        rows.append({
            "raider": raiders[rid], "pulls": n,
            "interrupts": c["interrupt"], "dispels": c["dispel"],
            # Per pull, with three decimals at most (owner, 2026-12-31: a raw division showed sixteen).
            "interrupts_pp": round(c["interrupt"] / n, 3) if n else None,
            "dispels_pp": round(c["dispel"] / n, 3) if n else None,
            "top_interrupts": top("interrupt"), "top_dispels": top("dispel"),
        })
    rows.sort(key=lambda r: -(r["interrupts"] + r["dispels"]))
    return rows


def tools_context(db: Session, filter: str = "defensives", tier_id: Optional[int] = None, night: Optional[str] = None,
                  boss: Optional[str] = None, limit: int = DEFAULT_DEATH_LIMIT) -> dict:
    """What the Defensives page shows, as plain data: the page's template (tools.html) and GET /api/tools
    read this same dict. `filter` picks the table: defensives (default), hp_pots or utility.

    `db` is the page's session (get_db): the guild the visitor picked, one difficulty (app/difficulty.py);
    `limit` is the wipe limit (app/death_limit.py)."""
    all_tiers = [_tier_data(t) for t in db.query(Tier).order_by(Tier.id).all()]
    current_tier = (
        db.query(Tier).filter(Tier.id == tier_id).first()
        if tier_id else db.query(Tier).filter(Tier.is_current == True).first()
    )

    rows: list[dict] = []
    boss_names: list[str] = []
    raid_nights: list[str] = []

    if current_tier:
        night_rows = (
            db.query(func.date(Report.report_date).label("night"))
            .filter(Report.tier_id == current_tier.id)
            .distinct()
            .order_by(func.date(Report.report_date).desc())
            .all()
        )
        raid_nights = [str(r.night) for r in night_rows]

        boss_q = (
            db.query(Fight.boss_name)
            .join(Report)
            .filter(Report.tier_id == current_tier.id)
        )
        if night:
            boss_q = boss_q.filter(cast(func.date(Report.report_date), String) == night)
        boss_names = sorted((r[0] for r in boss_q.distinct().all()), key=boss_order_key)

        # "utility" (interrupts & dispels) has its own rows, built below.
        event_types = {"defensives": ["defensive_cd"], "hp_pots": ["hp_pot"]}.get(filter, [])

        base_filter = [
            Report.tier_id == current_tier.id,
            CastEvent.event_type.in_(event_types),
            counted_casts(limit),
        ]
        if night:
            base_filter.append(cast(func.date(Report.report_date), String) == night)
        if boss:
            base_filter.append(Fight.boss_name == boss)

        summary = (
            db.query(
                Raider.id,
                Raider.name,
                Raider.class_name,
                Raider.role,
                func.count(CastEvent.id).label("total"),
                func.sum(CastEvent.heal_amount).label("total_heal"),
                func.avg(CastEvent.heal_amount).label("avg_heal"),
            )
            .join(CastEvent, CastEvent.raider_id == Raider.id)
            .join(Fight, CastEvent.fight_id == Fight.id)
            .join(Report, Fight.report_id == Report.id)
            .filter(*base_filter)
            .group_by(Raider.id, Raider.name, Raider.class_name, Raider.role)
            .order_by(func.count(CastEvent.id).desc())
            .all()
        )

        top_ability_q = (
            db.query(
                CastEvent.raider_id,
                CastEvent.ability_name,
                func.count(CastEvent.id).label("cnt"),
            )
            .join(Fight, CastEvent.fight_id == Fight.id)
            .join(Report, Fight.report_id == Report.id)
            .filter(*base_filter)
            .group_by(CastEvent.raider_id, CastEvent.ability_name)
            .all()
        )
        ability_map: dict[int, list] = {}
        for rid, aname, cnt in top_ability_q:
            ability_map.setdefault(rid, []).append((aname or "Unknown", cnt))
        for rid in ability_map:
            ability_map[rid].sort(key=lambda x: x[1], reverse=True)

        # Pulls each raider was actually in (same filters) — the per-fight average's divisor.
        played_q = (
            db.query(FightPlayer.raider_id, func.count(FightPlayer.fight_id))
            .join(Fight, FightPlayer.fight_id == Fight.id)
            .join(Report, Fight.report_id == Report.id)
            .filter(Report.tier_id == current_tier.id)
        )
        if night:
            played_q = played_q.filter(cast(func.date(Report.report_date), String) == night)
        if boss:
            played_q = played_q.filter(Fight.boss_name == boss)
        pulls_played = dict(played_q.group_by(FightPlayer.raider_id).all())

        for raider_id, name, class_name, role, total, total_heal, avg_heal in summary:
            abilities = ability_map.get(raider_id, [])
            top3 = [f"{name} ×{cnt}" for name, cnt in abilities[:3]]

            def _fmt_heal(n):
                if not n:
                    return None
                if n >= 1_000_000:
                    return f"{n/1_000_000:.1f}M"
                if n >= 1_000:
                    return f"{n/1_000:.0f}K"
                return str(int(n))

            rows.append({
                "raider_id": raider_id,
                "raider": name,
                "class_name": class_name or "—",
                "role": role or "—",
                "total": total,
                "top_abilities": top3,
                "per_fight": f"{total / (pulls_played.get(raider_id) or 1):.1f}",
                "total_heal": _fmt_heal(total_heal),
                "avg_heal": _fmt_heal(avg_heal),
            })

        if filter == "utility":
            rows = _utility_rows(db, current_tier.id, night, boss, pulls_played)

    return {
        "tier": _tier_data(current_tier),
        "all_tiers": all_tiers,
        "selected_tier_id": current_tier.id if current_tier else None,
        "filter": filter,
        "rows": rows,
        "boss_names": boss_names,
        "raid_nights": raid_nights,
        "selected_night": night or "",
        "selected_boss": boss or "",
    }


@router.get("/tools", response_class=HTMLResponse)
def tools_page(
    request: Request,
    filter: str = "defensives",
    tier_id: Optional[int] = Query(default=None),
    night: Optional[str] = Query(default=None),
    boss: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    limit: int = Depends(death_limit),
):
    return templates.TemplateResponse(request, "tools.html", {
        "request": request,
        "flash_messages": pop_flash(request),
        **tools_context(db, filter, tier_id, night, boss, limit),
    })


@router.get("/api/tools")
def tools_json(
    filter: str = "defensives",
    tier_id: Optional[int] = Query(default=None),
    night: Optional[str] = Query(default=None),
    boss: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    limit: int = Depends(death_limit),
):
    """The Defensives page's data as JSON, with the page's query parameters (tools_context): one table,
    picked by `filter` — defensives (defensive cooldowns, the default), hp_pots or utility."""
    return tools_context(db, filter, tier_id, night, boss, limit)
