from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import flash, pop_flash, require_auth
from app.models import CastEvent, Death, Fight, Raider, RaiderNote, RaiderStatus, Report, Tier

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


def _get_current_tier(db: Session) -> Optional[Tier]:
    return db.query(Tier).filter(Tier.is_current == True).first()


@router.get("/", response_class=HTMLResponse)
def root(request: Request, _=Depends(require_auth)):
    return RedirectResponse(url="/dashboard", status_code=302)


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard(
    request: Request,
    db: Session = Depends(get_db),
    _=Depends(require_auth),
    tier_id: Optional[int] = Query(default=None),
    night: Optional[str] = Query(default=None),
    boss: Optional[str] = Query(default=None),
):
    all_tiers = db.query(Tier).order_by(Tier.id).all()
    tier = (
        db.query(Tier).filter(Tier.id == tier_id).first()
        if tier_id else _get_current_tier(db)
    )

    death_counts: dict[int, int] = {}
    def_counts: dict[int, int] = {}
    pot_counts: dict[int, int] = {}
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
            boss_q = boss_q.filter(func.date(Report.report_date) == night)
        boss_names = [r[0] for r in boss_q.distinct().order_by(Fight.boss_name).all()]

        # Base stat queries
        death_q = (
            db.query(Death.raider_id, func.count(Death.id))
            .join(Fight)
            .join(Report)
            .filter(Report.tier_id == tier.id, Death.is_wipe_wipe == False)
        )
        def_q = (
            db.query(CastEvent.raider_id, func.count(CastEvent.id))
            .join(Fight)
            .join(Report)
            .filter(Report.tier_id == tier.id, CastEvent.event_type == "defensive_cd")
        )
        pot_q = (
            db.query(CastEvent.raider_id, func.count(CastEvent.id))
            .join(Fight)
            .join(Report)
            .filter(Report.tier_id == tier.id, CastEvent.event_type == "hp_pot")
        )

        # Night filter applied first, then boss filter
        if night:
            death_q = death_q.filter(func.date(Report.report_date) == night)
            def_q   = def_q.filter(func.date(Report.report_date) == night)
            pot_q   = pot_q.filter(func.date(Report.report_date) == night)

        if boss:
            death_q = death_q.filter(Fight.boss_name == boss)
            def_q   = def_q.filter(Fight.boss_name == boss)
            pot_q   = pot_q.filter(Fight.boss_name == boss)

        death_counts = {r[0]: r[1] for r in death_q.group_by(Death.raider_id).all()}
        def_counts   = {r[0]: r[1] for r in def_q.group_by(CastEvent.raider_id).all()}
        pot_counts   = {r[0]: r[1] for r in pot_q.group_by(CastEvent.raider_id).all()}

    raiders = (
        db.query(Raider)
        .outerjoin(RaiderStatus)
        .filter(Raider.is_active == True)
        .order_by(Raider.role, Raider.name)
        .all()
    )

    hidden_raiders = (
        db.query(Raider)
        .filter(Raider.is_active == False)
        .order_by(Raider.role, Raider.name)
        .all()
    )

    # Percentile-based death badge colors with minimum thresholds:
    # top 20% → red (only if ≥5 deaths), 20–50% → yellow (only if ≥3 deaths), rest → green.
    # 0 deaths and anyone below the minimum thresholds are always green.
    # Only active raiders are considered — hidden raiders don't affect the curve.
    death_colors: dict[int, str] = {}
    if raiders:
        n = len(raiders)
        red_cutoff    = max(1, round(n * 0.20))
        yellow_cutoff = max(1, round(n * 0.50))
        sorted_by_deaths = sorted(raiders, key=lambda r: death_counts.get(r.id, 0), reverse=True)
        for rank, raider in enumerate(sorted_by_deaths):
            count = death_counts.get(raider.id, 0)
            if count == 0:
                death_colors[raider.id] = "bg-success"
            elif rank < red_cutoff and count >= 5:
                death_colors[raider.id] = "bg-danger"
            elif rank < yellow_cutoff and count >= 3:
                death_colors[raider.id] = "bg-warning text-dark"
            else:
                death_colors[raider.id] = "bg-success"

    note_rows = (
        db.query(RaiderNote.raider_id, func.max(RaiderNote.updated_at).label("last"))
        .group_by(RaiderNote.raider_id)
        .all()
    )
    last_review: dict[int, Optional[datetime]] = {r.raider_id: r.last for r in note_rows}

    return templates.TemplateResponse("dashboard.html", {
        "request": request,
        "flash_messages": pop_flash(request),
        "tier": tier,
        "all_tiers": all_tiers,
        "selected_tier_id": tier.id if tier else None,
        "raiders": raiders,
        "hidden_raiders": hidden_raiders,
        "death_counts": death_counts,
        "def_counts": def_counts,
        "pot_counts": pot_counts,
        "death_colors": death_colors,
        "last_review": last_review,
        "raid_nights": raid_nights,
        "selected_night": night or "",
        "boss_names": boss_names,
        "selected_boss": boss or "",
    })


@router.get("/dashboard/stats")
def dashboard_stats(
    request: Request,
    db: Session = Depends(get_db),
    _=Depends(require_auth),
    tier_id: Optional[int] = Query(default=None),
    night: Optional[str] = Query(default=None),
    boss: Optional[str] = Query(default=None),
):
    """Lightweight JSON endpoint for in-place dashboard updates."""
    tier = (
        db.query(Tier).filter(Tier.id == tier_id).first()
        if tier_id else _get_current_tier(db)
    )
    if not tier:
        return JSONResponse({"death_counts": {}, "def_counts": {}, "pot_counts": {}, "death_colors": {}, "boss_names": []})

    boss_q = db.query(Fight.boss_name).join(Report).filter(Report.tier_id == tier.id)
    if night:
        boss_q = boss_q.filter(func.date(Report.report_date) == night)
    boss_names = [r[0] for r in boss_q.distinct().order_by(Fight.boss_name).all()]

    death_q = (
        db.query(Death.raider_id, func.count(Death.id))
        .join(Fight).join(Report)
        .filter(Report.tier_id == tier.id, Death.is_wipe_wipe == False)
    )
    def_q = (
        db.query(CastEvent.raider_id, func.count(CastEvent.id))
        .join(Fight).join(Report)
        .filter(Report.tier_id == tier.id, CastEvent.event_type == "defensive_cd")
    )
    pot_q = (
        db.query(CastEvent.raider_id, func.count(CastEvent.id))
        .join(Fight).join(Report)
        .filter(Report.tier_id == tier.id, CastEvent.event_type == "hp_pot")
    )

    if night:
        death_q = death_q.filter(func.date(Report.report_date) == night)
        def_q   = def_q.filter(func.date(Report.report_date) == night)
        pot_q   = pot_q.filter(func.date(Report.report_date) == night)
    if boss:
        death_q = death_q.filter(Fight.boss_name == boss)
        def_q   = def_q.filter(Fight.boss_name == boss)
        pot_q   = pot_q.filter(Fight.boss_name == boss)

    death_counts = {r[0]: r[1] for r in death_q.group_by(Death.raider_id).all()}
    def_counts   = {r[0]: r[1] for r in def_q.group_by(CastEvent.raider_id).all()}
    pot_counts   = {r[0]: r[1] for r in pot_q.group_by(CastEvent.raider_id).all()}

    raiders = db.query(Raider).filter(Raider.is_active == True).all()
    death_colors: dict[int, str] = {}
    if raiders:
        n = len(raiders)
        red_cutoff    = max(1, round(n * 0.20))
        yellow_cutoff = max(1, round(n * 0.50))
        for rank, r in enumerate(sorted(raiders, key=lambda r: death_counts.get(r.id, 0), reverse=True)):
            count = death_counts.get(r.id, 0)
            if count == 0:
                death_colors[r.id] = "bg-success"
            elif rank < red_cutoff and count >= 5:
                death_colors[r.id] = "bg-danger"
            elif rank < yellow_cutoff and count >= 3:
                death_colors[r.id] = "bg-warning text-dark"
            else:
                death_colors[r.id] = "bg-success"

    return JSONResponse({
        "death_counts":  {str(k): v for k, v in death_counts.items()},
        "def_counts":    {str(k): v for k, v in def_counts.items()},
        "pot_counts":    {str(k): v for k, v in pot_counts.items()},
        "death_colors":  {str(k): v for k, v in death_colors.items()},
        "boss_names":    boss_names,
    })


@router.post("/dashboard/{raider_id}/status")
def update_status(
    raider_id: int,
    request: Request,
    status: str = Form(...),
    db: Session = Depends(get_db),
    _=Depends(require_auth),
):
    if status not in ("green", "yellow", "red"):
        return JSONResponse({"error": "invalid status"}, status_code=400)
    rs = db.query(RaiderStatus).filter(RaiderStatus.raider_id == raider_id).first()
    if rs:
        rs.status = status
        rs.updated_at = datetime.utcnow()
    else:
        db.add(RaiderStatus(raider_id=raider_id, status=status, updated_at=datetime.utcnow()))
    db.commit()
    return JSONResponse({"ok": True, "status": status})


@router.get("/tiers", response_class=HTMLResponse)
def tiers_page(request: Request, db: Session = Depends(get_db), _=Depends(require_auth)):
    tiers = db.query(Tier).order_by(Tier.id).all()
    return templates.TemplateResponse("tiers.html", {
        "request": request,
        "flash_messages": pop_flash(request),
        "tiers": tiers,
    })


@router.post("/tiers/{tier_id}/set-current")
def set_current_tier(
    tier_id: int,
    request: Request,
    db: Session = Depends(get_db),
    _=Depends(require_auth),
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
