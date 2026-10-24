"""Bosses page: progression (boss % per pull over time) and wipe analysis (what kills
the raid first, who dies first, where pulls end)."""
import json
from collections import Counter, defaultdict
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import pop_flash
from app.mechanics import WIPE_TRIGGERS, boss_order_key
from app.models import Death, EncounterPhase, Fight, FightPlayer, Raider, Report, Tier, WipeBlame
from app.templating import templates

router = APIRouter()

CHART_W, CHART_H, PAD_L, PAD_R, PAD_T, PAD_B = 900, 230, 44, 12, 14, 30


def phase_at(phase_starts: list, time_ms: int) -> Optional[int]:
    """WCL phase id active at time_ms, from [[phase_id, start_ms], ...]."""
    current = None
    for pid, start in sorted(phase_starts, key=lambda p: p[1]):
        if start <= time_ms:
            current = pid
    return current


def _chart(pulls: list[dict]) -> dict:
    """SVG coordinates for the progression chart: x = pull order, y = boss % left
    (100% at the top, 0% — the kill — at the bottom)."""
    n = len(pulls)
    plot_w, plot_h = CHART_W - PAD_L - PAD_R, CHART_H - PAD_T - PAD_B
    x = lambda i: PAD_L + (plot_w * i / (n - 1) if n > 1 else plot_w / 2)
    y = lambda pct: PAD_T + plot_h * (1 - pct / 100)      # 100% at the top, 0% (kill) at the bottom
    points, best_line, nights = [], [], []
    best = 100.0
    for i, p in enumerate(pulls):
        pct = p["pct"] if p["pct"] is not None else 100.0
        best = min(best, pct)
        points.append({**p, "x": round(x(i), 1), "y": round(y(pct), 1)})
        best_line.append(f"{x(i):.1f},{y(best):.1f}")
        if i == 0 or p["night"] != pulls[i - 1]["night"]:
            nights.append({"x": round(x(i), 1), "label": p["night"][5:]})   # MM-DD
    grid = [{"pct": g, "y": round(y(g), 1)} for g in (0, 25, 50, 75, 100)]
    return {"w": CHART_W, "h": CHART_H, "points": points, "best": " ".join(best_line), "nights": nights,
            "grid": grid, "left": PAD_L, "right": CHART_W - PAD_R, "bottom": CHART_H - PAD_B}


def boss_report(db: Session, tier_id: int, boss: str, night: Optional[str] = None) -> dict:
    q = (db.query(Fight, Report.report_date).join(Report)
         .filter(Report.tier_id == tier_id, Fight.boss_name == boss))
    if night:
        q = q.filter(func.date(Report.report_date) == night)
    rows = q.order_by(Report.report_date, Fight.start_time_ms).all()
    fights = [f for f, _ in rows]
    if not fights:
        return {}
    encounter = next((f.encounter_id for f in fights if f.encounter_id), None)
    phase_names = {p.phase_id: (p.name, p.is_intermission)
                   for p in db.query(EncounterPhase).filter(EncounterPhase.encounter_id == encounter)}
    name_of = lambda pid: phase_names.get(pid, (f"Phase {pid}" if pid else "—", False))[0]

    # Pulls lost to a wipe trigger before their 2nd death (WIPE_TRIGGERS in app/mechanics.py).
    triggers = {t.key: t for t in WIPE_TRIGGERS.get(boss, [])}
    blamed: dict[int, list] = defaultdict(list)
    for fid, r in (db.query(WipeBlame.fight_id, Raider).join(Raider, Raider.id == WipeBlame.raider_id)
                   .filter(WipeBlame.fight_id.in_([f.id for f in fights])).order_by(Raider.name)):
        blamed[fid].append(r)

    def lost_info(f, date):
        if not f.lost_at_ms:
            return None
        sec = max(0, (f.lost_at_ms - (f.start_time_ms or 0)) // 1000)
        t = triggers.get(f.lost_to)
        return {"night": str(date.date()) if date else "", "pull": f.pull_number, "at": f"{sec // 60}:{sec % 60:02d}",
                "trigger": t.label if t else f.lost_to, "raiders": blamed.get(f.id, []),
                "cause": (t.causes.get(f.lost_cause) if t else None) or f.lost_cause}

    pulls = [{"night": str(date.date()) if date else "", "pull": f.pull_number, "kill": f.is_kill,
              "pct": f.fight_pct, "phase": name_of(f.last_phase), "duration": (f.duration_ms or 0) // 1000,
              "lost": lost_info(f, date)}
             for f, date in rows]
    lost_pulls = [p["lost"] for p in pulls if p["lost"]]
    lost_players = {r.id: r for l in lost_pulls for r in l["raiders"]}
    lost_by = Counter(r.id for l in lost_pulls for r in l["raiders"])
    lost_no_player = Counter(l["cause"] for l in lost_pulls if not l["raiders"])   # None = cause unknown
    kills = [p for p in pulls if p["kill"]]
    wipes = [f for f in fights if not f.is_kill]
    best = min((p["pct"] for p in pulls if p["pct"] is not None), default=None)
    furthest = max((f.last_phase or 0 for f in fights), default=0)

    per_night: dict[str, list[dict]] = defaultdict(list)
    for p in pulls:
        per_night[p["night"]].append(p)
    nights = []
    for n, ps in per_night.items():
        pcts = [p["pct"] for p in ps if p["pct"] is not None]
        nights.append({"night": n, "pulls": len(ps), "kills": sum(p["kill"] for p in ps),
                       "best": min(pcts) if pcts else None, "avg": sum(pcts) / len(pcts) if pcts else None,
                       "furthest": max(ps, key=lambda p: (p["pct"] is not None, -(p["pct"] or 100)))["phase"]})

    end_phase = Counter(name_of(f.last_phase) for f in wipes)
    phase_order = sorted({f.last_phase for f in fights if f.last_phase})

    # Deaths (first 2 per pull, wipe-wipe cascades excluded), on wipes only.
    wipe_ids = {f.id: f for f in wipes}
    deaths = (db.query(Death, Raider).join(Raider, Raider.id == Death.raider_id)
              .filter(Death.fight_id.in_(wipe_ids), Death.is_wipe_wipe == False).all()) if wipe_ids else []
    first_by_ability = Counter()
    first_by_player = Counter()
    deaths_by_phase = Counter()
    players = {}
    for d, r in deaths:
        f = wipe_ids[d.fight_id]
        deaths_by_phase[name_of(phase_at(json.loads(f.phase_starts or "[]"), d.time_ms))] += 1
        # "Who dies first" = one of the first two deaths (the pull counts as lost from the 2nd),
        # same as the death counts everywhere else.
        first_by_player[r.id] += 1
        players[r.id] = r
        if d.death_order == 1:
            first_by_ability[(d.ability_name or "Unknown", d.ability_id)] += 1
    wipe_pulls_played = dict(db.query(FightPlayer.raider_id, func.count(FightPlayer.id))
                             .filter(FightPlayer.fight_id.in_(wipe_ids)).group_by(FightPlayer.raider_id).all()) if wipe_ids else {}
    total_first = sum(first_by_ability.values())
    return {
        "boss": boss, "pulls": len(pulls), "kills": len(kills), "best": best,
        "furthest": name_of(furthest) if furthest else "—",
        "first_kill": next((f"{p['night']} (pull {p['pull']})" for p in kills), None),
        "chart": _chart(pulls), "nights": nights,
        "end_phase": [(name_of(pid), end_phase.get(name_of(pid), 0)) for pid in phase_order],
        "wipes": len(wipes),
        "first_deaths": [{"ability": a, "ability_id": aid, "count": c, "share": c / total_first}
                         for (a, aid), c in first_by_ability.most_common(8)],
        "first_dyers": sorted(
            ({"raider": players[rid], "count": c, "wipe_pulls": wipe_pulls_played.get(rid, 0),
              "rate": c / wipe_pulls_played[rid] if wipe_pulls_played.get(rid) else None}
             for rid, c in first_by_player.items()),
            key=lambda x: -(x["rate"] or 0))[:10],
        "deaths_by_phase": [(name_of(pid), deaths_by_phase.get(name_of(pid), 0)) for pid in phase_order],
        "lost_pulls": lost_pulls,
        "lost_triggers": sorted({l["trigger"] for l in lost_pulls}),
        "lost_by": [{"raider": lost_players[rid], "count": c} for rid, c in lost_by.most_common()],
        "lost_no_player": sorted(lost_no_player.items(), key=lambda x: (x[0] is None, -x[1])),
    }


@router.get("/bosses", response_class=HTMLResponse)
def bosses_page(
    request: Request,
    tier_id: Optional[int] = Query(default=None),
    night: Optional[str] = Query(default=None),
    boss: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    all_tiers = db.query(Tier).order_by(Tier.id).all()
    tier = (db.query(Tier).filter(Tier.id == tier_id).first() if tier_id
            else db.query(Tier).filter(Tier.is_current == True).first())
    raid_nights, boss_names = [], []
    if tier:
        raid_nights = [str(n) for (n,) in db.query(func.date(Report.report_date)).filter(Report.tier_id == tier.id)
                       .distinct().order_by(func.date(Report.report_date).desc()).all()]
        bq = db.query(Fight.boss_name, func.min(Report.report_date), func.min(Fight.start_time_ms)) \
            .join(Report).filter(Report.tier_id == tier.id)
        if night:
            bq = bq.filter(func.date(Report.report_date) == night)
        boss_names = sorted((b for b, _, _ in bq.group_by(Fight.boss_name).all()), key=boss_order_key)
    selected_boss = boss if boss in boss_names else ""
    sections = [boss_report(db, tier.id, b, night) for b in ([selected_boss] if selected_boss else boss_names)]
    return templates.TemplateResponse(request, "bosses.html", {
        "request": request,
        "flash_messages": pop_flash(request),
        "all_tiers": all_tiers,
        "selected_tier_id": tier.id if tier else None,
        "raid_nights": raid_nights,
        "selected_night": night or "",
        "boss_names": boss_names,
        "selected_boss": selected_boss,
        "sections": [s for s in sections if s],
    })
