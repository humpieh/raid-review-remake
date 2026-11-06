"""Guild check page: another guild's logs (scratch DB, app/services/guild_check.py), one row per player,
coloured against that guild's own average. Same counting rules as every other page (docs/data-rules.md)."""
from collections import Counter
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.death_limit import DEFAULT_DEATH_LIMIT, counted_deaths, death_limit, trigger_counts
from app.mechanics import BOSS_MECHANICS, boss_order_key
from app.models import Death, Fight, FightPlayer, Raider, Report, WipeBlame
from app.routers.mechanics import _mechanic_rows
from app.routers.raiders import raider_page
from app.services import guild_check
from app.templating import templates

router = APIRouter()

MIN_PULLS = 10   # fewer pulls (on the boss, for a mechanic column): rates greyed, not judged


def _tone(rate: Optional[float], avg: Optional[float]) -> str:
    """Colour against their own guild's average: at or under it green, up to 1.5x yellow, above red."""
    if rate is None or avg is None:
        return ""
    if rate == 0 or rate <= avg:
        return "good"
    return "warn" if rate <= avg * 1.5 else "bad"


def guild_report(db: Session, boss: Optional[str] = None, limit: int = DEFAULT_DEATH_LIMIT) -> dict:
    """Rows for the Guild check table. `boss` None = every boss in their logs, one row per player and
    each boss's mechanics as their own columns."""
    present = {b for (b,) in db.query(Fight.boss_name).distinct()}
    bosses = sorted(present, key=boss_order_key)
    scope = [boss] if boss in present else bosses
    fights = db.query(Fight).filter(Fight.boss_name.in_(scope)).all()
    fight_ids = [f.id for f in fights]
    wipe_ids = {f.id for f in fights if not f.is_kill}
    boss_of = {f.id: f.boss_name for f in fights}
    tier_of = {f.boss_name: f.report.tier_id for f in fights}

    pulls, wipe_pulls, boss_pulls = Counter(), Counter(), Counter()
    for rid, fid in db.query(FightPlayer.raider_id, FightPlayer.fight_id).filter(FightPlayer.fight_id.in_(fight_ids)):
        pulls[rid] += 1
        boss_pulls[(rid, boss_of[fid])] += 1
        if fid in wipe_ids:
            wipe_pulls[rid] += 1

    # Deaths on wipes (the first `limit`, wipe-wipes out), and who was each wipe's first death.
    deaths, first = Counter(), Counter()
    first_of_pull: dict[int, tuple] = {}
    for d in (db.query(Death).join(Fight, Fight.id == Death.fight_id)
              .filter(Death.fight_id.in_(wipe_ids), counted_deaths(limit)).all() if wipe_ids else []):
        deaths[d.raider_id] += 1
        key = (d.time_ms, d.death_order)
        if d.fight_id not in first_of_pull or key < first_of_pull[d.fight_id][0]:
            first_of_pull[d.fight_id] = (key, d.raider_id)
    for _, rid in first_of_pull.values():
        first[rid] += 1
    caused = Counter(rid for (rid,) in db.query(WipeBlame.raider_id).join(Fight, Fight.id == WipeBlame.fight_id)
                     .filter(WipeBlame.fight_id.in_(fight_ids), trigger_counts(limit)))

    # Mechanics: the Mechanics page's own counting, per boss.
    columns, hits, total = [], {}, Counter()
    for b in scope:
        mechanics = BOSS_MECHANICS.get(b, [])
        if not mechanics:
            continue
        columns += [{"key": (b, m.key), "label": m.label, "boss": b, "note": m.note} for m in mechanics]
        for row in _mechanic_rows(db, tier_of[b], b, None, limit):
            rid = row["raider"].id
            total[rid] += row["total"]
            for m in mechanics:
                hits[(rid, (b, m.key))] = row["counts"][m.key]

    raiders = db.query(Raider).filter(Raider.id.in_(pulls)).all() if pulls else []

    def rate(n, d):
        return n / d if d else None

    def average(num, den):   # the guild's own: all their events over all their pulls
        n, d = sum(num.values()), sum(den.values())
        return n / d if d else None

    avg = {"deaths": average(deaths, wipe_pulls), "first": average(first, wipe_pulls),
           "caused": average(caused, wipe_pulls), "mech": average(total, pulls)}
    for c in columns:
        num = {rid: hits.get((rid, c["key"])) or 0 for rid in pulls}
        den = {rid: boss_pulls[(rid, c["boss"])] for rid in pulls if hits.get((rid, c["key"])) is not None}
        c["avg"] = average({rid: num[rid] for rid in den}, den)

    rows = []
    for r in raiders:
        cells = []
        for c in columns:
            n, p = hits.get((r.id, c["key"])), boss_pulls[(r.id, c["boss"])]
            v = rate(n, p) if n is not None else None
            cells.append({"n": n, "pulls": p, "rate": v, "few": p < MIN_PULLS,
                          "tone": "" if p < MIN_PULLS else _tone(v, c["avg"])})
        few = pulls[r.id] < MIN_PULLS
        stat = lambda counts, den, k: {"n": counts[r.id], "rate": rate(counts[r.id], den),
                                       "tone": "" if few else _tone(rate(counts[r.id], den), avg[k])}
        rows.append({"raider": r, "pulls": pulls[r.id], "wipe_pulls": wipe_pulls[r.id], "few": few,
                     "deaths": stat(deaths, wipe_pulls[r.id], "deaths"), "first": stat(first, wipe_pulls[r.id], "first"),
                     "caused": stat(caused, wipe_pulls[r.id], "caused"), "mech": stat(total, pulls[r.id], "mech"),
                     "cells": cells})
    rows.sort(key=lambda x: (x["few"], -((x["mech"]["rate"] or 0) + (x["deaths"]["rate"] or 0)), x["raider"].name))

    reports = [{"code": code, "title": title, "date": date, "pulls": n} for code, title, date, n in (
        db.query(Report.wcl_code, Report.title, Report.report_date, func.count(Fight.id))
        .outerjoin(Fight, Fight.report_id == Report.id).group_by(Report.id).order_by(Report.report_date))]
    return {"bosses": bosses, "boss": boss if boss in present else "", "columns": columns, "rows": rows,
            "avg": avg, "reports": reports, "pulls": len(fights), "wipes": len(wipe_ids),
            "multi_boss": len({c["boss"] for c in columns}) > 1}


@router.get("/guild-check", response_class=HTMLResponse)
def guild_check_page(request: Request, boss: Optional[str] = Query(default=None), limit: int = Depends(death_limit)):
    report = None
    if guild_check.has_data():
        db = guild_check.scratch_session()
        try:
            report = guild_report(db, boss, limit)
        finally:
            db.close()
    return templates.TemplateResponse(request, "guild_check.html", {
        "request": request, "report": report, "min_pulls": MIN_PULLS,
        "jobs": guild_check.queue.jobs(), "importing": guild_check.queue.active(),
    })


@router.get("/guild-check/raiders/{raider_id}", response_class=HTMLResponse)
def guild_check_player(raider_id: int, request: Request, tier_id: Optional[int] = Query(default=None),
                       limit: int = Depends(death_limit)):
    """A player from their logs: the raider page on the scratch DB, read-only."""
    if not guild_check.has_data():
        return RedirectResponse(url="/guild-check", status_code=302)
    db = guild_check.scratch_session()
    try:
        return raider_page(request, db, raider_id, tier_id, limit, scout=True)
    finally:
        db.close()


class GuildImportRequest(BaseModel):
    urls: list[str]


@router.post("/guild-check/import")
def guild_check_import(body: GuildImportRequest):
    try:
        guild_check.start(body.urls)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"jobs": guild_check.queue.jobs()}


@router.get("/guild-check/status")
def guild_check_status():
    return {"active": guild_check.queue.active(), "jobs": guild_check.queue.jobs()}


@router.post("/guild-check/clear")
def guild_check_clear():
    if guild_check.queue.active():
        raise HTTPException(status_code=409, detail="An import is still running.")
    guild_check.queue.clear_finished()
    guild_check.clear()
    return {"ok": True}
