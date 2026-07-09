import json as _json
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import case, func
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.dependencies import flash, pop_flash, require_auth
from app.models import CastEvent, Death, Fight, Raider, RaiderNote, RaiderStatus, Report, Tier

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


def _deep_link(report_code: str, wcl_fight_id: int, time_ms: int, window: int = 5000) -> str:
    start = max(0, time_ms - window)
    end = time_ms + window
    return f"https://www.warcraftlogs.com/reports/{report_code}#fight={wcl_fight_id}&start={start}&end={end}"


@router.get("/raiders/{raider_id}", response_class=HTMLResponse)
def raider_view(
    raider_id: int,
    request: Request,
    db: Session = Depends(get_db),
    _=Depends(require_auth),
    tier_id: Optional[int] = Query(default=None),
):
    raider = db.query(Raider).filter(Raider.id == raider_id).first()
    if not raider:
        flash(request, "Raider not found.", "danger")
        return RedirectResponse(url="/dashboard", status_code=302)

    all_tiers = db.query(Tier).order_by(Tier.id).all()
    current_tier = (
        db.query(Tier).filter(Tier.id == tier_id).first()
        if tier_id else db.query(Tier).filter(Tier.is_current == True).first()
    )

    # All distinct raid nights for this tier (dropdown options)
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

    # Fetch all raider notes upfront — used for boss summary and general note
    all_notes = (
        db.query(RaiderNote).filter(RaiderNote.raider_id == raider_id).all()
        if current_tier else []
    )
    notes_by_boss = {n.boss_name: n for n in all_notes}

    # --- Boss summary table (bulk queries — replaces per-boss N+1 loop) ---
    boss_summary: list[dict] = []
    if current_tier:
        # Pull + kill counts per boss
        boss_stats_rows = (
            db.query(
                Fight.boss_name,
                func.count(Fight.id).label("pulls"),
                func.sum(case((Fight.is_kill == True, 1), else_=0)).label("kills"),
            )
            .join(Report)
            .filter(Report.tier_id == current_tier.id)
            .group_by(Fight.boss_name)
            .order_by(Fight.boss_name)
            .all()
        )

        # Raider deaths per boss, and per boss+night (for client-side night filtering)
        boss_death_rows = (
            db.query(
                Fight.boss_name,
                func.date(Report.report_date).label("night"),
                func.count(Death.id).label("deaths"),
            )
            .join(Death, Death.fight_id == Fight.id)
            .join(Report, Fight.report_id == Report.id)
            .filter(
                Report.tier_id == current_tier.id,
                Death.raider_id == raider_id,
                Death.is_wipe_wipe == False,
            )
            .group_by(Fight.boss_name, func.date(Report.report_date))
            .all()
        )
        deaths_by_boss: dict[str, int] = {}
        deaths_by_boss_night: dict[str, dict[str, int]] = {}
        for bn, night, cnt in boss_death_rows:
            deaths_by_boss[bn] = deaths_by_boss.get(bn, 0) + cnt
            deaths_by_boss_night.setdefault(bn, {})[str(night)] = cnt

        # Latest fight per boss (DISTINCT ON — PostgreSQL)
        latest_fights = (
            db.query(Fight)
            .options(joinedload(Fight.report))
            .join(Report)
            .filter(Report.tier_id == current_tier.id)
            .distinct(Fight.boss_name)
            .order_by(Fight.boss_name, Fight.id.desc())
            .all()
        )
        latest_by_boss = {f.boss_name: f for f in latest_fights}

        # Nights per boss
        boss_nights_rows = (
            db.query(Fight.boss_name, func.date(Report.report_date).label("night"))
            .join(Report, Fight.report_id == Report.id)
            .filter(Report.tier_id == current_tier.id)
            .distinct()
            .all()
        )
        nights_by_boss: dict[str, list[str]] = {}
        for bn, night in boss_nights_rows:
            nights_by_boss.setdefault(bn, []).append(str(night))

        for stats in boss_stats_rows:
            bn = stats.boss_name
            lf = latest_by_boss.get(bn)
            wcl_link = None
            if lf:
                wcl_link = (
                    f"https://www.warcraftlogs.com/reports/{lf.report.wcl_code}"
                    f"#fight={lf.wcl_fight_id}"
                )
            boss_summary.append({
                "boss_name": bn,
                "pulls": stats.pulls,
                "kills": stats.kills,
                "deaths": deaths_by_boss.get(bn, 0),
                "night_deaths": deaths_by_boss_night.get(bn, {}),
                "wcl_link": wcl_link,
                "note": notes_by_boss.get(bn),
                "nights": sorted(nights_by_boss.get(bn, []), reverse=True),
            })

    # --- Death timeline ---
    death_timeline: list[dict] = []
    if current_tier:
        deaths = (
            db.query(Death)
            .options(joinedload(Death.fight).joinedload(Fight.report))
            .join(Fight)
            .join(Report)
            .filter(Report.tier_id == current_tier.id, Death.raider_id == raider_id, Death.is_wipe_wipe == False)
            .order_by(Report.report_date, Fight.start_time_ms, Death.time_ms)
            .all()
        )

        raw_casts = (
            db.query(CastEvent.fight_id, CastEvent.ability_name, CastEvent.time_ms)
            .join(Fight, CastEvent.fight_id == Fight.id)
            .join(Report, Fight.report_id == Report.id)
            .filter(
                Report.tier_id == current_tier.id,
                CastEvent.raider_id == raider_id,
                CastEvent.event_type == "defensive_cd",
            )
            .all()
        )
        casts_by_fight: dict[int, list[tuple]] = {}
        for fight_id, ability_name, time_ms in raw_casts:
            casts_by_fight.setdefault(fight_id, []).append((ability_name, time_ms))

        _SURVIVAL_WINDOW_MS = 30_000

        for d in deaths:
            fight = d.fight
            report = fight.report
            pre_death_casts = [
                (aname, (cast_ms - d.time_ms) / 1000)
                for aname, cast_ms in casts_by_fight.get(fight.id, [])
                if d.time_ms - _SURVIVAL_WINDOW_MS <= cast_ms <= d.time_ms
            ]
            pre_death_casts.sort(key=lambda x: x[1], reverse=True)
            last_hits = None
            if d.last_hits:
                try:
                    last_hits = _json.loads(d.last_hits)
                except Exception:
                    pass

            death_timeline.append({
                "date": report.report_date,
                "boss": fight.boss_name,
                "pull": fight.pull_number,
                "is_kill": fight.is_kill,
                "ability": d.ability_name,
                "ability_id": d.ability_id,
                "last_hits": last_hits,
                "link": _deep_link(d.report_code, fight.wcl_fight_id, d.time_ms),
                "survival_abilities": pre_death_casts,
            })

    # --- Cast event timeline ---
    cast_timeline: list[dict] = []
    if current_tier:
        # Individual events (not pre-aggregated) so multi-use rows (e.g. 2 healthstones
        # in one pull) can be expanded to show each instance's own heal amount + link.
        raw_rows = (
            db.query(
                Report.report_date,
                Fight.boss_name,
                Fight.pull_number,
                Fight.wcl_fight_id,
                CastEvent.ability_name,
                CastEvent.ability_id,
                CastEvent.event_type,
                CastEvent.report_code,
                CastEvent.time_ms,
                CastEvent.heal_amount,
            )
            .join(Fight, CastEvent.fight_id == Fight.id)
            .join(Report, Fight.report_id == Report.id)
            .filter(Report.tier_id == current_tier.id, CastEvent.raider_id == raider_id)
            .order_by(Report.report_date, Fight.start_time_ms, CastEvent.ability_name, CastEvent.time_ms)
            .all()
        )

        def _fmt_heal(n):
            if not n:
                return None
            if n >= 1_000_000:
                return f"{n/1_000_000:.1f}M"
            if n >= 1_000:
                return f"{n/1_000:.0f}K"
            return str(int(n))

        groups: dict[tuple, dict] = {}
        group_order: list[tuple] = []
        for (report_date, boss_name, pull_number, wcl_fight_id,
             ability_name, ability_id, event_type, report_code,
             time_ms, heal_amount) in raw_rows:
            key = (report_date, boss_name, pull_number, ability_name, event_type)
            if key not in groups:
                groups[key] = {
                    "date": report_date,
                    "boss": boss_name,
                    "pull": pull_number,
                    "type": event_type,
                    "ability": ability_name or "Unknown",
                    "ability_id": ability_id,
                    "instances": [],
                }
                group_order.append(key)
            groups[key]["instances"].append({
                "time_ms": time_ms,
                "heal_amount_raw": heal_amount,
                "link": _deep_link(report_code, wcl_fight_id, time_ms),
            })

        for key in group_order:
            g = groups[key]
            insts = g.pop("instances")
            count = len(insts)
            g["count"] = count
            g["link"] = insts[0]["link"]
            if count == 1:
                raw = insts[0]["heal_amount_raw"]
                g["heal_amount"] = _fmt_heal(raw)
                g["is_overheal"] = raw == 0
                g["instances"] = []
            else:
                # "Matched a heal event" (raw is not None) is what qualifies an
                # ability for the drill-down — a 0 (overheal) still counts as matched,
                # only a never-matched ability (pure defensive) is excluded.
                heal_values = [i["heal_amount_raw"] for i in insts if i["heal_amount_raw"] is not None]
                if heal_values:
                    # Only offer the per-cast drill-down for abilities that actually
                    # heal — a pure defensive (Dark Pact, Aspect of the Turtle, etc.)
                    # cast multiple times just shows its count, nothing to expand into.
                    total = sum(heal_values)
                    g["heal_amount"] = _fmt_heal(total)
                    g["is_overheal"] = total == 0
                    g["instances"] = [
                        {
                            "heal_amount": _fmt_heal(i["heal_amount_raw"]),
                            "is_overheal": i["heal_amount_raw"] == 0,
                            "link": i["link"],
                        }
                        for i in insts
                    ]
                else:
                    g["heal_amount"] = None
                    g["is_overheal"] = False
                    g["instances"] = []
            cast_timeline.append(g)

    # --- Deaths per week for trend chart ---
    week_deaths: dict[str, int] = {}
    for entry in death_timeline:
        if entry["date"]:
            week_key = entry["date"].strftime("%Y-W%V")
            week_deaths[week_key] = week_deaths.get(week_key, 0) + 1
    chart_labels = sorted(week_deaths)
    chart_data = [week_deaths[w] for w in chart_labels]

    # General note (boss_name=None) — already fetched in notes_by_boss above
    general_note = notes_by_boss.get(None)

    return templates.TemplateResponse("raider.html", {
        "request": request,
        "flash_messages": pop_flash(request),
        "raider": raider,
        "tier": current_tier,
        "boss_summary": boss_summary,
        "death_timeline": death_timeline,
        "cast_timeline": cast_timeline,
        "chart_labels": chart_labels,
        "chart_data": chart_data,
        "general_note": general_note,
        "raid_nights": raid_nights,
        "all_tiers": all_tiers,
        "selected_tier_id": current_tier.id if current_tier else None,
    })


@router.post("/raiders/{raider_id}/notes")
def save_note(
    raider_id: int,
    request: Request,
    boss_name: str = Form(""),
    officer_comment: str = Form(""),
    focus_next_tier: str = Form(""),
    db: Session = Depends(get_db),
    _=Depends(require_auth),
):
    boss = boss_name.strip() or None
    note = (
        db.query(RaiderNote)
        .filter(RaiderNote.raider_id == raider_id, RaiderNote.boss_name == boss)
        .first()
    )
    if note:
        note.officer_comment = officer_comment.strip() or None
        note.focus_next_tier = focus_next_tier.strip() or None
        note.updated_at = datetime.utcnow()
    else:
        db.add(RaiderNote(
            raider_id=raider_id,
            boss_name=boss,
            officer_comment=officer_comment.strip() or None,
            focus_next_tier=focus_next_tier.strip() or None,
            updated_at=datetime.utcnow(),
        ))
    db.commit()
    flash(request, "Notes saved.", "success")
    return RedirectResponse(url=f"/raiders/{raider_id}", status_code=302)


@router.post("/raiders/{raider_id}/hide")
def hide_raider(
    raider_id: int,
    request: Request,
    db: Session = Depends(get_db),
    _=Depends(require_auth),
):
    raider = db.query(Raider).filter(Raider.id == raider_id).first()
    if not raider:
        flash(request, "Raider not found.", "danger")
        return RedirectResponse(url="/dashboard", status_code=302)
    raider.is_active = False
    db.commit()
    flash(request, f"{raider.name} is now hidden from the dashboard.", "success")
    return RedirectResponse(url=f"/raiders/{raider_id}", status_code=302)


@router.post("/raiders/{raider_id}/reactivate")
def reactivate_raider(
    raider_id: int,
    request: Request,
    db: Session = Depends(get_db),
    _=Depends(require_auth),
):
    raider = db.query(Raider).filter(Raider.id == raider_id).first()
    if not raider:
        flash(request, "Raider not found.", "danger")
        return RedirectResponse(url="/dashboard", status_code=302)
    raider.is_active = True
    db.commit()
    flash(request, f"{raider.name} is back on the dashboard.", "success")
    return RedirectResponse(url=f"/raiders/{raider_id}", status_code=302)


@router.post("/raiders/{raider_id}/delete")
def delete_raider(
    raider_id: int,
    request: Request,
    db: Session = Depends(get_db),
    _=Depends(require_auth),
):
    raider = db.query(Raider).filter(Raider.id == raider_id).first()
    if not raider:
        flash(request, "Raider not found.", "danger")
        return RedirectResponse(url="/dashboard", status_code=302)
    name = raider.name
    db.query(Death).filter(Death.raider_id == raider_id).delete()
    db.query(CastEvent).filter(CastEvent.raider_id == raider_id).delete()
    db.query(RaiderNote).filter(RaiderNote.raider_id == raider_id).delete()
    db.query(RaiderStatus).filter(RaiderStatus.raider_id == raider_id).delete()
    db.delete(raider)
    db.commit()
    flash(request, f"{name} has been removed.", "success")
    return RedirectResponse(url="/dashboard", status_code=302)


@router.post("/raiders/{raider_id}/update")
def update_raider(
    raider_id: int,
    request: Request,
    role: str = Form(""),
    spec_name: str = Form(""),
    db: Session = Depends(get_db),
    _=Depends(require_auth),
):
    raider = db.query(Raider).filter(Raider.id == raider_id).first()
    if not raider:
        flash(request, "Raider not found.", "danger")
        return RedirectResponse(url="/dashboard", status_code=302)
    if role.strip():
        raider.role = role.strip()
    if spec_name.strip():
        raider.spec_name = spec_name.strip()
    db.commit()
    flash(request, "Raider updated.", "success")
    return RedirectResponse(url=f"/raiders/{raider_id}", status_code=302)
