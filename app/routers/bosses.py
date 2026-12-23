"""Bosses page: progression (boss % per pull over time) and wipe analysis (what kills
the raid first, who dies first, where pulls end)."""
import json
import logging
from collections import Counter, defaultdict
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel
from sqlalchemy import String, cast, func
from sqlalchemy.orm import Session

from app import difficulty
from app.database import get_db
from app.death_limit import DEFAULT_DEATH_LIMIT, counted_deaths, death_limit
from app.dependencies import pop_flash
from app.mechanics import WIPE_TRIGGERS, boss_order_key, cause_text
from app.models import Death, EncounterPhase, Fight, FightPlayer, Raider, Report, Tier, WipeBlame
from app.routers.mechanics import plain_data
from app.services.manual_blames import add_blames, remove_blame
from app.templating import templates

logger = logging.getLogger(__name__)
router = APIRouter()

CHART_W, CHART_H, PAD_L, PAD_R, PAD_T, PAD_B = 900, 230, 44, 12, 14, 30


def phase_at(phase_starts: list, time_ms: int) -> Optional[int]:
    """WCL phase id active at time_ms, from [[phase_id, start_ms], ...]."""
    current = None
    for pid, start in sorted(phase_starts, key=lambda p: p[1]):
        if start <= time_ms:
            current = pid
    return current


def phase_path(f: Fight) -> list[int]:
    """Phase ids in the order the pull went through them (WCL phaseTransitions). WCL's lastPhase counts
    stages without intermissions (Coiled Altar's Stage Three = 3, phase id 4), so it isn't a phase id."""
    path = [pid for pid, _ in sorted(json.loads(f.phase_starts or "[]"), key=lambda p: p[1])]
    return path or ([f.last_phase] if f.last_phase else [])


def _chart(pulls: list[dict], phases: list[tuple], by_phase: bool) -> dict:
    """SVG coordinates for the progression chart: x = pull order, y = how far the pull got (lower = further).
    The plot is split into equal bands, one per phase (phases = [(phase id, label, full name, is intermission)]),
    P1 at the top. by_phase (bosses that go through their phases in order): each dot sits in the band of the
    phase its pull ended in, ordered by boss % left within the band (from the most to the least HP a pull
    ended that phase with; P1 starts at 100%, the last phase ends at 0% = the kill). Otherwise, and without
    bands, y = boss % left (100% at the top, 0% at the bottom)."""
    n = len(pulls)
    plot_w, plot_h = CHART_W - PAD_L - PAD_R, CHART_H - PAD_T - PAD_B
    x = lambda i: PAD_L + (plot_w * i / (n - 1) if n > 1 else plot_w / 2)
    hp_y = lambda pct: PAD_T + plot_h * (1 - pct / 100)
    band_h = plot_h / len(phases) if len(phases) > 1 else 0
    band_of = {ph[0]: i for i, ph in enumerate(phases)} if band_h else {}
    by_phase = by_phase and bool(band_of)
    pct_of = lambda p: p["pct"] if p["pct"] is not None else 100.0
    ranges = {}   # band -> (most, least) % left
    if by_phase:
        for i in range(len(phases)):
            pcts = [pct_of(p) for p in pulls if band_of.get(p["end_phase"]) == i]
            if pcts:
                ranges[i] = (100.0 if i == 0 else max(pcts), 0.0 if i == len(phases) - 1 else min(pcts))

    def y(p):
        i = band_of.get(p["end_phase"]) if by_phase else None
        if i is None:
            return hp_y(pct_of(p))
        if p["kill"]:
            return PAD_T + plot_h
        hi, lo = ranges[i]
        frac = 0.5 if hi <= lo else min(1.0, max(0.0, (hi - pct_of(p)) / (hi - lo)))
        return PAD_T + band_h * (i + 0.1 + 0.8 * frac)    # kept off the band's edges

    points, best_line, nights = [], [], []
    best = PAD_T
    for i, p in enumerate(pulls):
        py = y(p)
        best = max(best, py)
        points.append({**p, "x": round(x(i), 1), "y": round(py, 1)})
        best_line.append(f"{x(i):.1f},{best:.1f}")
        if i == 0 or p["night"] != pulls[i - 1]["night"]:
            nights.append({"x": round(x(i), 1), "label": p["night"][5:]})   # MM-DD
    if by_phase:   # the most % left a pull ended each band with, at its top (0% = the kill at the bottom)
        grid = [{"label": f"{hi:.0f}%", "y": round(PAD_T + band_h * (i + (0.5 if hi - lo < 1 else 0)) + 9, 1),
                 "line": False} for i, (hi, lo) in sorted(ranges.items())]
        if len(phases) - 1 in ranges:
            grid.append({"label": "0%", "y": round(PAD_T + plot_h, 1), "line": False})
    else:
        grid = [{"label": f"{g}%", "y": round(hp_y(g) + 4, 1), "line_y": round(hp_y(g), 1), "line": True}
                for g in (0, 25, 50, 75, 100)]
    stage = 0
    bands = []
    for i, (_, label, name, inter) in enumerate(phases):
        stage += not inter
        bands.append({"label": label, "name": name, "cls": "int" if inter else (stage - 1) % 4 + 1,
                      "y": round(PAD_T + band_h * i, 1), "h": round(band_h, 1)})
    return {"w": CHART_W, "h": CHART_H, "points": points, "best": " ".join(best_line), "nights": nights,
            "grid": grid, "bands": bands if band_h else [], "by_phase": by_phase, "top": PAD_T,
            "left": PAD_L, "right": CHART_W - PAD_R, "bottom": CHART_H - PAD_B}


def boss_report(db: Session, tier_id: int, boss: str, night: Optional[str] = None,
                limit: int = DEFAULT_DEATH_LIMIT) -> dict:
    q = (db.query(Fight, Report.report_date).join(Report)
         .filter(Report.tier_id == tier_id, Fight.boss_name == boss))
    if night:
        q = q.filter(cast(func.date(Report.report_date), String) == night)
    rows = q.order_by(Report.report_date, Fight.start_time_ms).all()
    fights = [f for f, _ in rows]
    if not fights:
        return {}
    encounter = next((f.encounter_id for f in fights if f.encounter_id), None)
    phase_names = {p.phase_id: (p.name, p.is_intermission)
                   for p in db.query(EncounterPhase).filter(EncounterPhase.encounter_id == encounter)}
    name_of = lambda pid: phase_names.get(pid, (f"Phase {pid}" if pid else "—", False))[0]
    paths = {f.id: phase_path(f) for f in fights}

    def step_name(path: list[int], k: int) -> str:
        """Name of the k-th phase (1-based) of a pull; a phase seen before gets its count, e.g. "Howling Maelstrom #2"."""
        if not path:
            return "—"
        seen = path[:k].count(path[k - 1])
        return name_of(path[k - 1]) + (f" #{seen}" if seen > 1 else "")

    # Pulls lost to a wipe trigger before their limit-th death (WIPE_TRIGGERS in app/mechanics.py).
    triggers = {t.key: t for t in WIPE_TRIGGERS.get(boss, [])}
    blamed: dict[int, list] = defaultdict(list)
    by_hand: dict[tuple, Optional[str]] = {}   # (fight, raider) -> note, for blames added by hand
    for fid, r, manual, note in (db.query(WipeBlame.fight_id, Raider, WipeBlame.manual, WipeBlame.note)
                                 .join(Raider, Raider.id == WipeBlame.raider_id)
                                 .filter(WipeBlame.fight_id.in_([f.id for f in fights])).order_by(Raider.name)):
        blamed[fid].append(r)
        if manual:
            by_hand[(fid, r.id)] = note or ""

    def lost_info(f, date):
        if not f.lost_at_ms or (f.lost_from_deaths or 1) > limit:
            return None
        sec = max(0, (f.lost_at_ms - (f.start_time_ms or 0)) // 1000)
        t = triggers.get(f.lost_to)
        return {"fight_id": f.id, "night": str(date.date()) if date else "", "pull": f.pull_number,
                "at": f"{sec // 60}:{sec % 60:02d}", "trigger": t.label if t else f.lost_to, "raiders": blamed.get(f.id, []),
                "by_hand": {rid: note for (fid, rid), note in by_hand.items() if fid == f.id},
                "cause": cause_text(t, f.lost_cause)}

    pulls = [{"night": str(date.date()) if date else "", "pull": f.pull_number, "kill": f.is_kill,
              "pct": f.fight_pct, "phase": step_name(paths[f.id], len(paths[f.id])),
              "end_phase": paths[f.id][-1] if paths[f.id] else None, "duration": (f.duration_ms or 0) // 1000,
              "lost": lost_info(f, date)}
             for f, date in rows]
    lost_pulls = [p["lost"] for p in pulls if p["lost"]]
    lost_players = {r.id: r for l in lost_pulls for r in l["raiders"]}
    lost_by = Counter(r.id for l in lost_pulls for r in l["raiders"])
    lost_no_player = Counter(l["cause"] for l in lost_pulls if not l["raiders"])   # None = cause unknown
    lost_by_hand = Counter(rid for l in lost_pulls for rid in l["by_hand"])
    kills = [p for p in pulls if p["kill"]]
    wipes = [f for f in fights if not f.is_kill]
    best = min((p["pct"] for p in pulls if p["pct"] is not None), default=None)
    longest = max(paths.values(), key=len)
    # Chart bands: the boss's phases in WCL's order; stages are P1, P2, ..., intermissions "Intermission".
    phase_ids = sorted(phase_names) or sorted({pid for path in paths.values() for pid in path})
    phases, stage = [], 0
    for pid in phase_ids:
        inter = phase_names.get(pid, ("", False))[1]
        stage += not inter
        phases.append((pid, "Intermission" if inter else f"P{stage}", name_of(pid), inter))
    in_order = all(len(set(path)) == len(path) for path in paths.values())   # no phase comes back

    per_night: dict[str, list[dict]] = defaultdict(list)
    for p in pulls:
        per_night[p["night"]].append(p)
    nights = []
    for n, ps in per_night.items():
        pcts = [p["pct"] for p in ps if p["pct"] is not None]
        nights.append({"night": n, "pulls": len(ps), "kills": sum(p["kill"] for p in ps),
                       "best": min(pcts) if pcts else None, "avg": sum(pcts) / len(pcts) if pcts else None,
                       "furthest": max(ps, key=lambda p: (p["pct"] is not None, -(p["pct"] or 100)))["phase"]})

    end_phase = Counter(name_of(paths[f.id][-1]) for f in wipes if paths[f.id])
    phase_order = sorted({pid for path in paths.values() for pid in path})

    # Deaths (the first `limit` per pull, wipe-wipe cascades excluded), on wipes only.
    wipe_ids = {f.id: f for f in wipes}
    deaths = (db.query(Death, Raider).join(Raider, Raider.id == Death.raider_id).join(Fight, Fight.id == Death.fight_id)
              .filter(Death.fight_id.in_(wipe_ids), counted_deaths(limit)).all()) if wipe_ids else []
    first_by_ability = Counter()
    first_by_player = Counter()
    deaths_by_phase = Counter()
    players = {}
    # "Killed by" = each wipe's first death (a Spirit of Redemption, death_order 0, can be it).
    first_of_pull = {}
    for d, _ in sorted(deaths, key=lambda dr: (dr[0].time_ms, dr[0].death_order)):
        first_of_pull.setdefault(d.fight_id, d.id)
    first_ids = set(first_of_pull.values())
    for d, r in deaths:
        f = wipe_ids[d.fight_id]
        deaths_by_phase[name_of(phase_at(json.loads(f.phase_starts or "[]"), d.time_ms))] += 1
        # "Who dies first" = one of the first `limit` deaths (the pull counts as lost from the last) plus any
        # Spirit of Redemption before it, same as the death counts everywhere else.
        first_by_player[r.id] += 1
        players[r.id] = r
        if d.id in first_ids:
            first_by_ability[(d.ability_name or "Unknown", d.ability_id)] += 1
    wipe_pulls_played = dict(db.query(FightPlayer.raider_id, func.count(FightPlayer.id))
                             .filter(FightPlayer.fight_id.in_(wipe_ids)).group_by(FightPlayer.raider_id).all()) if wipe_ids else {}
    total_first = sum(first_by_ability.values())
    return {
        "boss": boss, "pulls": len(pulls), "kills": len(kills), "best": best,
        "furthest": step_name(longest, len(longest)),
        "first_kill": next((f"{p['night']} (pull {p['pull']})" for p in kills), None),
        "chart": _chart(pulls, phases, in_order), "nights": nights,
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
        "lost_by": [{"raider": lost_players[rid], "count": c, "by_hand": lost_by_hand.get(rid, 0)} for rid, c in lost_by.most_common()],
        "lost_no_player": sorted(lost_no_player.items(), key=lambda x: (x[0] is None, -x[1])),
    }


def bosses_context(db: Session, tier_id: Optional[int] = None, night: Optional[str] = None,
                   boss: Optional[str] = None, limit: int = DEFAULT_DEATH_LIMIT) -> dict:
    """What the Bosses page shows: the template's context without `request` and the flash messages, and what
    GET /api/bosses returns (as plain data): the filter bar's tiers, raid nights and bosses, and one section per
    boss (boss_report). The session is the page's own (get_db): it sees the visitor's guild and the difficulty
    they are looking at, nothing else."""
    all_tiers = db.query(Tier).order_by(Tier.id).all()
    tier = (db.query(Tier).filter(Tier.id == tier_id).first() if tier_id
            else db.query(Tier).filter(Tier.is_current == True).first())
    raid_nights, boss_names = [], []
    if tier:
        raid_nights = [str(n) for (n,) in db.query(func.date(Report.report_date)).filter(Report.tier_id == tier.id)
                       .distinct().order_by(func.date(Report.report_date).desc()).all()]
        bq = db.query(Fight.boss_name, func.min(Report.report_date), func.min(Fight.start_time_ms)) \
            .join(Report).filter(Report.tier_id == tier.id)
        if difficulty.shown(db):
            bq = bq.filter(Fight.difficulty == difficulty.shown(db))
        if night:
            bq = bq.filter(cast(func.date(Report.report_date), String) == night)
        boss_names = sorted((b for b, _, _ in bq.group_by(Fight.boss_name).all()), key=boss_order_key)
    selected_boss = boss if boss in boss_names else ""
    sections = [boss_report(db, tier.id, b, night, limit) for b in ([selected_boss] if selected_boss else boss_names)]
    return {
        "all_tiers": all_tiers,
        "selected_tier_id": tier.id if tier else None,
        "raid_nights": raid_nights,
        "selected_night": night or "",
        "boss_names": boss_names,
        "selected_boss": selected_boss,
        "sections": [s for s in sections if s],
    }


@router.get("/bosses", response_class=HTMLResponse)
def bosses_page(
    request: Request,
    tier_id: Optional[int] = Query(default=None),
    night: Optional[str] = Query(default=None),
    boss: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    limit: int = Depends(death_limit),
):
    return templates.TemplateResponse(request, "bosses.html", {
        "request": request,
        "flash_messages": pop_flash(request),
        **bosses_context(db, tier_id, night, boss, limit),
    })


@router.get("/api/bosses")
def bosses_json(
    tier_id: Optional[int] = Query(default=None),
    night: Optional[str] = Query(default=None),
    boss: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    limit: int = Depends(death_limit),
):
    """The Bosses page's data as JSON for the Angular app: the page's context as plain data (docs/api/bosses.md)."""
    return JSONResponse(plain_data(bosses_context(db, tier_id, night, boss, limit)))


# --- Blame by hand (owner, 2026-10-25): for pulls lost to a wipe trigger whose cause the log can't prove. ---

EGG_LEFT_MS = 2_000   # a carrier whose egg ended this shortly before the loss still counts as a carrier


@router.get("/bosses/blame/candidates")
def blame_candidates(fight_id: int, db: Session = Depends(get_db)):
    """Players in the pull, egg carriers at the moment it was lost first (the log's player list, ~2 WCL
    points, + the debuff events, cached since the import; carriers left out if WCL can't be reached)."""
    fight = db.get(Fight, fight_id)
    if not fight or fight.lost_at_ms is None:
        raise HTTPException(404, "Not a pull lost to a wipe trigger.")
    players = (db.query(Raider).join(FightPlayer, FightPlayer.raider_id == Raider.id)
               .filter(FightPlayer.fight_id == fight_id).order_by(Raider.name).all())
    carriers = set()
    debuff = next((t.carrier_debuff for t in WIPE_TRIGGERS.get(fight.boss_name, []) if t.carrier_debuff), 0)
    if debuff:
        try:
            from app.config import settings
            from app.services import wcl_auth
            from app.services.wcl import WCLClient
            from app.services.wcl_cache import for_session
            wcl = WCLClient(settings.wcl_client_id, settings.wcl_client_secret, user_token=wcl_auth.get_user_token(),
                            cache=for_session(db))
            code = db.get(Report, fight.report_id).wcl_code
            held: dict[int, list] = {}
            for e in sorted(wcl.fetch_debuff_events(code, [fight.wcl_fight_id], [debuff]), key=lambda e: e["timestamp"]):
                if e.get("type") == "applydebuff":
                    held.setdefault(e["targetID"], []).append([e["timestamp"], None])
                elif e.get("type") == "removedebuff" and held.get(e["targetID"]):
                    held[e["targetID"]][-1][1] = e["timestamp"]
            t = fight.lost_at_ms
            ids = {a for a, spans in held.items()
                   if any(s <= t and (r is None or r >= t - EGG_LEFT_MS) for s, r in spans)}
            names = {a["id"]: a["name"] for a in wcl.fetch_report(code)["reportData"]["report"]["masterData"]["actors"]}
            carriers = {names.get(a) for a in ids}
        except Exception:   # offline / signed out: just the plain list
            logger.warning("Blame candidates: no carriers for fight %s", fight_id, exc_info=True)
            carriers = set()
    blamed = {rid for (rid,) in db.query(WipeBlame.raider_id).filter(WipeBlame.fight_id == fight_id)}
    return {"players": sorted(({"id": r.id, "name": r.name, "class_name": r.class_name, "carrier": r.name in carriers,
                                "blamed": r.id in blamed} for r in players), key=lambda p: (not p["carrier"], p["name"]))}


class BlameRequest(BaseModel):
    fight_id: int
    raider_ids: list[int] = []
    note: str = ""


@router.post("/bosses/blame")
def blame_add(body: BlameRequest, db: Session = Depends(get_db)):
    try:
        add_blames(db, body.fight_id, body.raider_ids, body.note)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@router.post("/bosses/blame/remove")
def blame_remove(body: BlameRequest, db: Session = Depends(get_db)):
    try:
        for rid in body.raider_ids:
            remove_blame(db, body.fight_id, rid)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}
