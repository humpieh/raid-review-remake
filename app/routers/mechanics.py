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
from app.mechanics import (BOSS_MECHANICS, Mechanic, boss_order_key, count_hits, counted_events, death_ability_ids,
                           hit_clusters, same_mistake)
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
    pulls played and hits per mechanic. Like the rest of the app, events after a
    pull's limit-th death (the wipe limit) are ignored — the pull is lost by then."""
    fight_q = db.query(Fight.id).join(Report).filter(Report.tier_id == tier_id, Fight.boss_name == boss)
    if night:
        fight_q = fight_q.filter(cast(func.date(Report.report_date), String) == night)
    fight_ids = [fid for (fid,) in fight_q.all()]
    if not fight_ids:
        return []
    # Who played which role in each pull (players swap roles between nights).
    pull_role: dict[tuple, Optional[str]] = {}
    pulls: dict[int, int] = {}
    for raider_id, fight_id, role in (db.query(FightPlayer.raider_id, FightPlayer.fight_id, FightPlayer.role)
                                      .filter(FightPlayer.fight_id.in_(fight_ids)).all()):
        pull_role[(raider_id, fight_id)] = role
        pulls[raider_id] = pulls.get(raider_id, 0) + 1

    times: dict[tuple, list[int]] = {}   # (raider, mechanic, fight) -> event times
    damage: dict[tuple, int] = {}         # (raider, mechanic, fight) -> damage taken
    events: dict[tuple, list] = {}        # (raider, mechanic, fight) -> (time, amount)
    by_ability: dict[tuple, list] = {}    # (raider, mechanic, ability, fight) -> (time, amount)
    blamed: set[tuple] = set()            # (raider, mechanic, fight) standing for a wipe blame: role not judged
    # limit-th death or a wipe trigger, whichever came first; per-pull rules; wipe blames (counted_events).
    for e in counted_events(db, fight_ids, limit=limit):
        k = (e.raider_id, e.mechanic, e.fight_id)
        times.setdefault(k, []).append(e.time_ms)
        damage[k] = damage.get(k, 0) + (e.amount or 0)
        events.setdefault(k, []).append((e.time_ms, e.amount or 0))
        by_ability.setdefault((e.raider_id, e.mechanic, e.ability_id, e.fight_id), []).append((e.time_ms, e.amount or 0))
        if e.blamed:
            blamed.add(k)

    raider_ids = set(pulls) | {rid for rid, _, _ in times}
    raiders = db.query(Raider).filter(Raider.id.in_(raider_ids), Raider.is_active == True).all()
    main_role = {r.id: r.role for r in raiders}
    mechanics = BOSS_MECHANICS.get(boss, [])
    by_key = {m.key: m for m in mechanics}

    def role_in(raider_id: int, fight_id: int):
        return pull_role.get((raider_id, fight_id)) or main_role.get(raider_id)

    def judged(raider_id: int, m, fight_id: int) -> bool:
        return (raider_id, m.key, fight_id) in blamed or role_in(raider_id, fight_id) not in m.exclude_roles

    # A mechanic only counts in pulls where the player's role there isn't excluded
    # (e.g. Sever for whoever tanked that pull) — except a wipe blame.
    hits: dict[tuple, int] = {}
    avoidable: dict[int, int] = {}   # raider -> damage taken from counted mechanic hits
    damage_by: dict[tuple, int] = {}  # (raider, mechanic) -> the same, per mechanic
    for (raider_id, mechanic, fight_id), ts in times.items():
        m = by_key.get(mechanic)
        if m and m.sources[0][0] != "death" and judged(raider_id, m, fight_id):
            hits[(raider_id, mechanic)] = hits.get((raider_id, mechanic), 0) + count_hits(ts, m.application_gap_ms)
            avoidable[raider_id] = avoidable.get(raider_id, 0) + damage[(raider_id, mechanic, fight_id)]
            damage_by[(raider_id, mechanic)] = damage_by.get((raider_id, mechanic), 0) + damage[(raider_id, mechanic, fight_id)]

    # `same_as`: a hit also counted in another column (a Caustic Waves hit that hatched an egg) shows in
    # both, but the total and the damage total count it once (the other column's events are the same
    # WCL damage events, so their damage is the copy left out).
    twice: dict[int, int] = {}          # raider -> hits counted in two columns
    twice_damage: dict[int, int] = {}   # raider -> damage of those hits' copies in the other column
    for (raider_id, mechanic, fight_id), evs in events.items():
        m = by_key.get(mechanic)
        other = m and m.same_as and by_key.get(m.same_as[0])
        if not other or not judged(raider_id, m, fight_id) or not judged(raider_id, other, fight_id):
            continue
        others = by_ability.get((raider_id, other.key, m.same_as[1], fight_id), [])
        copied: set = set()     # the other column's events already left out through an earlier hit
        for hit in hit_clusters(evs):
            matching = [(s, a) for s, a in others if same_mistake([t for t, _ in hit], [s])]
            if matching:
                twice[raider_id] = twice.get(raider_id, 0) + 1
                # Each of the other column's events is one copy: it is left out once, however many of these
                # hits are the same mistake as it.
                fresh = [pair for pair in matching if pair not in copied]
                copied.update(fresh)
                twice_damage[raider_id] = twice_damage.get(raider_id, 0) + sum(a for _, a in fresh)

    # "death" mechanics: one per death whose killing blow was the ability.
    death_mechs = [(m, death_ability_ids(m)) for m in mechanics if death_ability_ids(m)]
    if death_mechs:
        all_ids = {aid for _, ids in death_mechs for aid in ids}
        for raider_id, fight_id, aid in (
            db.query(Death.raider_id, Death.fight_id, Death.ability_id).join(Fight)
            .filter(Death.fight_id.in_(fight_ids), counted_deaths(limit), Death.ability_id.in_(all_ids)).all()
        ):
            for m, ids in death_mechs:
                if aid in ids and role_in(raider_id, fight_id) not in m.exclude_roles:
                    hits[(raider_id, m.key)] = hits.get((raider_id, m.key), 0) + 1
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
        dmg = avoidable.get(r.id, 0) - twice_damage.get(r.id, 0)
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
