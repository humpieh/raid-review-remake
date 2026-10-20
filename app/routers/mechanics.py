from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import APP_DIR
from app.database import get_db
from app.dependencies import pop_flash
from app.models import Fight, Report, Tier

router = APIRouter()
templates = Jinja2Templates(directory=APP_DIR / "templates")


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

    return templates.TemplateResponse(request, "mechanics.html", {
        "request": request,
        "flash_messages": pop_flash(request),
        "all_tiers": all_tiers,
        "selected_tier_id": tier.id if tier else None,
        "boss_names": boss_names,
        "selected_boss": boss if boss in boss_names else "",
    })
