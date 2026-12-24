from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy import String, case, cast, func
from sqlalchemy.orm import Session

from app.database import get_db
from app.death_limit import counted_casts, counted_deaths, death_limit, trigger_counts
from app.templating import templates
from app.dependencies import flash, home_path, pop_flash
from app.mechanics import BOSS_MECHANICS, boss_order_key
from app.models import CastEvent, Death, Fight, FightPlayer, Raider, Report, Tier, WipeBlame
from app.routers.mechanics import _mechanic_rows

router = APIRouter()


def _get_current_tier(db: Session) -> Optional[Tier]:
    return db.query(Tier).filter(Tier.is_current == True).first()


# Raiders with fewer wipe pulls than this aren't colour-ranked on deaths/pull (too little data).
MIN_PULLS_FOR_RANKING = 10


def _roster_stats(db: Session, tier: Tier, night: Optional[str], boss: Optional[str], limit: int) -> dict:
    """Per-raider totals and per-pull rates for the dashboard (page and filter endpoint)."""
    def scoped(q):
        q = q.filter(Report.tier_id == tier.id)
        if night:
            q = q.filter(cast(func.date(Report.report_date), String) == night)
        if boss:
            q = q.filter(Fight.boss_name == boss)
        return q

    count_by = lambda q, col: dict(scoped(q).group_by(col).all())
    # Wipes only: a death on a kill pull didn't cost the raid anything.
    deaths = count_by(db.query(Death.raider_id, func.count(Death.id)).join(Fight).join(Report)
                      .filter(counted_deaths(limit), Fight.is_kill == False), Death.raider_id)
    defs = count_by(db.query(CastEvent.raider_id, func.count(CastEvent.id)).join(Fight).join(Report)
                    .filter(CastEvent.event_type == "defensive_cd", counted_casts(limit)), CastEvent.raider_id)
    pots = count_by(db.query(CastEvent.raider_id, func.count(CastEvent.id)).join(Fight).join(Report)
                    .filter(CastEvent.event_type == "hp_pot", counted_casts(limit)), CastEvent.raider_id)
    played = db.query(FightPlayer.raider_id, func.count(FightPlayer.fight_id)) \
        .join(Fight, FightPlayer.fight_id == Fight.id).join(Report, Fight.report_id == Report.id)
    pulls = count_by(played, FightPlayer.raider_id)
    wipe_pulls = count_by(played.filter(Fight.is_kill == False), FightPlayer.raider_id)

    death_rate = {rid: deaths.get(rid, 0) / n for rid, n in wipe_pulls.items() if n}
    # Pulls lost to a wipe trigger (e.g. a viper on Ula'tek) whose cause was this player — verified causes only.
    wipes_caused = count_by(db.query(WipeBlame.raider_id, func.count(WipeBlame.id)).join(Fight, WipeBlame.fight_id == Fight.id)
                            .join(Report).filter(trigger_counts(limit)), WipeBlame.raider_id)

    # Colour by deaths per wipe pull, relative to the raid: top 20% red, next 30% yellow,
    # rest green; too few pulls -> grey (not judged).
    raiders = db.query(Raider).filter(Raider.is_active == True).all()
    ranked = sorted((r for r in raiders if wipe_pulls.get(r.id, 0) >= MIN_PULLS_FOR_RANKING),
                    key=lambda r: death_rate.get(r.id, 0), reverse=True)
    red_cutoff, yellow_cutoff = max(1, round(len(ranked) * 0.20)), max(1, round(len(ranked) * 0.50))
    colors: dict[int, str] = {r.id: "bg-secondary" for r in raiders}
    for rank, r in enumerate(ranked):
        rate = death_rate.get(r.id, 0)
        colors[r.id] = ("bg-success" if rate == 0 else "bg-danger" if rank < red_cutoff
                        else "bg-warning" if rank < yellow_cutoff else "bg-success")

    per_pull = lambda counts: {rid: counts.get(rid, 0) / n for rid, n in pulls.items() if n}

    # Avoidable damage taken: the Mechanics page's own count (counted hits only: nothing after a pull's
    # limit-th death, excluded roles left out), summed over the bosses in scope. Per pull = over all their pulls
    # in scope, like the raider page's per-night trend.
    avoidable: dict[int, int] = {}
    for b in ([boss] if boss else BOSS_MECHANICS):
        for row in _mechanic_rows(db, tier.id, b, night, limit):
            if row["damage"]:
                avoidable[row["raider"].id] = avoidable.get(row["raider"].id, 0) + row["damage"]

    # Headline numbers for the tiles above the table.
    fights = scoped(db.query(Fight.id, Fight.boss_name, Fight.is_kill, func.date(Report.report_date)).join(Report)).all()
    bosses = {b for _, b, _, _ in fights}
    killed = {b for _, b, k, _ in fights if k}
    total_wipe_pulls = sum(wipe_pulls.values())
    summary = {
        "nights": len({n for _, _, _, n in fights}),
        "pulls": len(fights),
        "killed": f"{len(killed)}/{len(bosses)}",
        "raid_death_rate": f"{sum(deaths.values()) / total_wipe_pulls:.2f}" if total_wipe_pulls else "—",
    }
    return {"deaths": deaths, "defs": defs, "pots": pots, "pulls": pulls, "wipe_pulls": wipe_pulls,
            "death_rate": death_rate, "def_rate": per_pull(defs), "pot_rate": per_pull(pots),
            "avoidable": avoidable, "avoidable_rate": per_pull(avoidable),
            "wipes_caused": wipes_caused,
            "death_colors": colors, "summary": summary}


@router.get("/", response_class=HTMLResponse)
def root(request: Request):
    return RedirectResponse(url=home_path(), status_code=302)


def _tier_data(tier: Optional[Tier]) -> Optional[dict]:
    """A tier as plain data: every column the page's template can read (dates as ISO 8601)."""
    if tier is None:
        return None
    return {"id": tier.id, "name": tier.name, "wcl_zone_id": tier.wcl_zone_id,
            "is_current": bool(tier.is_current),
            "start_date": tier.start_date.isoformat() if tier.start_date else None,
            "end_date": tier.end_date.isoformat() if tier.end_date else None}


def _raider_data(raider: Raider) -> dict:
    """A raider as plain data: the columns the dashboard lists."""
    return {"id": raider.id, "name": raider.name, "role": raider.role, "class_name": raider.class_name,
            "spec_name": raider.spec_name, "is_active": bool(raider.is_active)}


def _plain_stats(stats: dict) -> dict:
    """_roster_stats as JSON carries it (the page's script reads it this way too): every per-raider map with
    its raider ids as strings, the summary as it is."""
    return {key: ({str(rid): n for rid, n in values.items()} if key != "summary" else values)
            for key, values in stats.items()}


def dashboard_context(db: Session, tier_id: Optional[int], night: Optional[str], boss: Optional[str],
                      limit: int) -> dict:
    """What the dashboard page is built from (dashboard.html), as plain data. The page renders it and
    GET /api/dashboard returns it (docs/api/dashboard.md). db is the visitor's session (get_db), so it holds
    the difficulty they look at (app/difficulty.py)."""
    all_tiers = [_tier_data(t) for t in db.query(Tier).order_by(Tier.id)]
    tier = (
        db.query(Tier).filter(Tier.id == tier_id).first()
        if tier_id else _get_current_tier(db)
    )

    stats: dict = {}
    boss_names: list[str] = []
    raid_nights: list[str] = []

    if tier:
        # All distinct raid nights for this tier (most recent first)
        night_rows = (
            db.query(func.date(Report.report_date).label("night"))
            .filter(Report.tier_id == tier.id)
            .distinct()
            .order_by(func.date(Report.report_date).desc())
            .all()
        )
        raid_nights = [str(r.night) for r in night_rows]

        # Boss names — filtered by night first so the dropdown only shows
        # bosses actually pulled that evening
        boss_q = (
            db.query(Fight.boss_name)
            .join(Report)
            .filter(Report.tier_id == tier.id)
        )
        if night:
            boss_q = boss_q.filter(cast(func.date(Report.report_date), String) == night)
        boss_names = sorted((r[0] for r in boss_q.distinct().all()), key=boss_order_key)
        stats = _roster_stats(db, tier, night, boss, limit)

    role_order = case((Raider.role == "tank", 0), (Raider.role == "healer", 1), else_=2)
    raiders = (
        db.query(Raider)
        .filter(Raider.is_active == True)
        .order_by(role_order, Raider.name)
        .all()
    )

    hidden_raiders = (
        db.query(Raider)
        .filter(Raider.is_active == False)
        .order_by(role_order, Raider.name)
        .all()
    )

    return {
        "tier": _tier_data(tier),
        "all_tiers": all_tiers,
        "selected_tier_id": tier.id if tier else None,
        "raiders": [_raider_data(r) for r in raiders],
        "hidden_raiders": [_raider_data(r) for r in hidden_raiders],
        "s": _plain_stats(stats),
        "min_pulls": MIN_PULLS_FOR_RANKING,
        "raid_nights": raid_nights,
        "selected_night": night or "",
        "boss_names": boss_names,
        "selected_boss": boss or "",
    }


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard(
    request: Request,
    db: Session = Depends(get_db),
    tier_id: Optional[int] = Query(default=None),
    night: Optional[str] = Query(default=None),
    boss: Optional[str] = Query(default=None),
    limit: int = Depends(death_limit),
):
    return templates.TemplateResponse(request, "dashboard.html", {
        **dashboard_context(db, tier_id, night, boss, limit),
        "request": request,
        "flash_messages": pop_flash(request),
    })


@router.get("/api/dashboard")
def dashboard_json(
    request: Request,
    db: Session = Depends(get_db),
    tier_id: Optional[int] = Query(default=None),
    night: Optional[str] = Query(default=None),
    boss: Optional[str] = Query(default=None),
    limit: int = Depends(death_limit),
):
    """The dashboard page's data as JSON, for the Angular app: the page's own context (dashboard_context)
    with the page's filters. docs/api/dashboard.md."""
    return JSONResponse(dashboard_context(db, tier_id, night, boss, limit))


@router.get("/dashboard/stats")
def dashboard_stats(
    request: Request,
    db: Session = Depends(get_db),
    tier_id: Optional[int] = Query(default=None),
    night: Optional[str] = Query(default=None),
    boss: Optional[str] = Query(default=None),
    limit: int = Depends(death_limit),
):
    """Lightweight JSON endpoint for in-place dashboard updates."""
    tier = (
        db.query(Tier).filter(Tier.id == tier_id).first()
        if tier_id else _get_current_tier(db)
    )
    if not tier:
        return JSONResponse({"stats": {}, "boss_names": []})

    boss_q = db.query(Fight.boss_name).join(Report).filter(Report.tier_id == tier.id)
    if night:
        boss_q = boss_q.filter(cast(func.date(Report.report_date), String) == night)
    boss_names = sorted((r[0] for r in boss_q.distinct().all()), key=boss_order_key)

    stats = _roster_stats(db, tier, night, boss, limit)
    return JSONResponse({
        "stats": _plain_stats(stats),
        "boss_names": boss_names,
    })


@router.get("/tiers", response_class=HTMLResponse)
def tiers_page(request: Request, db: Session = Depends(get_db)):
    tiers = db.query(Tier).order_by(Tier.id).all()
    return templates.TemplateResponse(request, "tiers.html", {
        "request": request,
        "flash_messages": pop_flash(request),
        "tiers": tiers,
    })


@router.post("/tiers/{tier_id}/set-current")
def set_current_tier(
    tier_id: int,
    request: Request,
    db: Session = Depends(get_db),
):
    db.query(Tier).update({"is_current": False})
    tier = db.query(Tier).filter(Tier.id == tier_id).first()
    if not tier:
        flash(request, "Tier not found.", "danger")
    else:
        tier.is_current = True
        flash(request, f"Active tier set to {tier.name}.", "success")
    db.commit()
    return RedirectResponse(url="/tiers", status_code=302)
