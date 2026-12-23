"""Improve tab — fetching and the background job (owner's rules, 2026-10-24).

Runs only when the owner picks a boss on a raider's Improve tab (or presses Update): never on a timer,
never from imports. One analysis at a time on its own thread, at most IN_FLIGHT WCL requests at once,
and it waits while an import is running. Only summaries are stored (improve_references /
improve_analyses, one row per group / per raider + boss): no raw events are kept.

Reference group: the REF_COUNT best parses of the raider's spec on that boss (Mythic kills) from the
last REF_DAYS days, in the raider's WCL item-level bracket — DPS rankings for damage dealers, HPS for
healers. Fetched once and reused for REF_REUSE_DAYS by every raider of that spec.
"""
import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from statistics import median
from typing import Callable, Optional

from app.config import settings
from app import guilds, store
from app.difficulty import MYTHIC
from app.database import session_for
from app.improve import DROP_AT_FLAGS, bracket_for, clean_play_flags, compare_build
from app.mechanics import avoidable_hits, avoidable_mechanics
from app.models import EncounterPhase, TrackedAbility
from app.rotation import (ACTIVE_MITIGATION, am_compare, cd_window_compare, compare_rotation, cooldown_rows, dot_drop_compare,
                          infer_cooldowns, phase_horizon, ramp_compare, window_from_json)
from app.services.improve_rotation import (MAX_PULLS, english_names, names_from_casts, raider_am, raider_cd_windows,
                                           raider_dot_gaps, raider_ramp, raider_windows, reference_am, reference_cd_windows,
                                           reference_dot_gaps, reference_ramp, reference_windows)
from app.models import Fight, FightPlayer, ImproveAnalysis, ImproveReference, Raider, Report
from app.services import game_data, wcl_auth
from app.services.wcl import WCLClient
from app.services.wcl_cache import for_session

logger = logging.getLogger(__name__)

REF_COUNT = 20
REF_POOL = 40                   # candidates checked for clean play (at most), to keep REF_COUNT
CHECK_BATCH = 5                 # after REF_COUNT checked, see every CHECK_BATCH whether REF_COUNT are clean
WINDOW_FORMAT = 2               # window stats from before DoT uptime per boss (format 1) are recomputed
REF_FORMAT = 2                  # stored reference groups without the clean-play check (format 1) are refetched
REF_DAYS = 14
REF_REUSE_DAYS = 7
MAX_RANKING_PAGES = 5           # 100 parses a page, 1 WCL point each
MIN_REFS = 8                    # fewer recent parses than this in the bracket: not enough to compare
IN_FLIGHT = 4
REF_READERS = 4                 # top players' kills checked / read at once (their requests share the IN_FLIGHT slots)
IMPORT_WAIT_S = 5
# Hosted (app/store.py): an analysis runs inside the request that asked for it, and a request may only run
# so long. Its progress is its heartbeat: one silent on it for longer than this was cut off with its
# request. Longer than the slowest stretch without a progress message (one Warcraft Logs query that times
# out twice: three 120 s attempts).
LEASE_S = 420
POINTS_NEW_GROUP = 400          # WCL points a run may cost when the spec's reference group is fetched first (measured ~230–365)
POINTS_RUN = 100                # ... and when it exists (measured ~25–100: their latest 30 pulls)
RATE_LIMIT_QUERY = "{ rateLimitData { limitPerHour pointsSpentThisHour pointsResetIn } }"

RANKINGS_QUERY = """
query Rankings($encounter: Int!, $difficulty: Int!, $className: String!, $specName: String!, $metric: CharacterRankingMetricType, $bracket: Int, $page: Int) {
  worldData {
    encounter(id: $encounter) {
      zone { brackets { min max bucket type } }
      characterRankings(difficulty: $difficulty, className: $className, specName: $specName, metric: $metric,
                        bracket: $bracket, page: $page, includeCombatantInfo: true)
    }
  }
}
"""
BRACKETS_QUERY = """
query Brackets($encounter: Int!) {
  worldData { encounter(id: $encounter) { zone { brackets { min max bucket type } } } }
}
"""
PLAYER_DETAILS_QUERY = """
query Details($code: String!, $fightIds: [Int]!) {
  reportData { report(code: $code) { playerDetails(fightIDs: $fightIds, includeCombatantInfo: true) } }
}
"""

# One top player's kill, for the clean-play check (each in `report(code: $code) { ... }` form, so they batch).
# For DamageTaken / Interrupts / Dispels `sourceID` is the player themselves (targetID silently matches nothing).
CLEAN_DEATHS_QUERY = """
query CleanDeaths($code: String!, $fightIds: [Int]!) {
  reportData { report(code: $code) { events(fightIDs: $fightIds, dataType: Deaths, hostilityType: Friendlies, limit: 10000) { data } } }
}
"""
CLEAN_TAKEN_QUERY = """
query CleanTaken($code: String!, $fightIds: [Int]!, $actor: Int!, $filter: String!) {
  reportData { report(code: $code) { events(fightIDs: $fightIds, dataType: DamageTaken, sourceID: $actor, filterExpression: $filter, limit: 10000) { data } } }
}
"""
CLEAN_UTILITY_QUERY = """
query CleanUtility($code: String!, $fightIds: [Int]!, $actor: Int!, $dataType: EventDataType!) {
  reportData { report(code: $code) { events(fightIDs: $fightIds, dataType: $dataType, sourceID: $actor, limit: 10000) { data } } }
}
"""
CLEAN_TARGETS_QUERY = """
query CleanTargets($code: String!, $fightIds: [Int]!, $actor: Int!) {
  reportData { report(code: $code) { table(fightIDs: $fightIds, dataType: DamageDone, sourceID: $actor, viewBy: Target, translate: true) } }
}
"""

wcl_name = lambda s: (s or "").replace(" ", "")      # "Death Knight" -> "DeathKnight", "Beast Mastery" -> "BeastMastery"


def _secondaries(stats: dict) -> dict:
    return {k: (stats.get(k) or {}).get("min", 0) for k in ("Crit", "Haste", "Mastery", "Versatility")}


def _build(talents, gear, stats=None) -> dict:
    """A player's build in app.improve's shape. talents: [(entry id, points)]; gear: WCL gear list."""
    gear = [g for g in gear or [] if g]
    return {"talents": {int(t): int(p) for t, p in talents if int(p) > 0},
            "effects": sorted({e for g in gear for e in game_data.gear_effects(g.get("bonusIDs"))}),
            "stats": _secondaries(stats or {})}


def _from_json(build: dict) -> dict:
    """A build read back from JSON (stored reference groups): its dict keys are strings again."""
    return {**build, "talents": {int(t): p for t, p in build["talents"].items()}}


def _player_details(wcl: WCLClient, code: str, fight_id: int, name: str) -> Optional[dict]:
    data = wcl.query(PLAYER_DETAILS_QUERY, {"code": code, "fightIds": [fight_id]}, cache_report=code)
    details = ((data["reportData"]["report"] or {}).get("playerDetails") or {}).get("data", {}).get("playerDetails", {})
    return next((p for group in details.values() for p in group if p.get("name") == name), None)


def _checks(wcl: WCLClient, code: str, fight_id: int, actor: int, boss: str, metric: str) -> dict:
    """The clean-play signals of one top player's kill (app.improve.clean_play_flags), all asked in one
    batched request on their log (~5 WCL points, cached: finished logs don't change)."""
    avoid_ids = sorted({aid for m in avoidable_mechanics(boss) for _, aid in m.sources})
    base = {"code": code, "fightIds": [fight_id]}
    queries = {"deaths": (CLEAN_DEATHS_QUERY, base),
               "kicks": (CLEAN_UTILITY_QUERY, {**base, "actor": actor, "dataType": "Interrupts"}),
               "dispels": (CLEAN_UTILITY_QUERY, {**base, "actor": actor, "dataType": "Dispels"})}
    if avoid_ids:
        queries["taken"] = (CLEAN_TAKEN_QUERY, {**base, "actor": actor, "filter": f"ability.id in ({', '.join(map(str, avoid_ids))})"})
    if metric == "dps":
        queries["targets"] = (CLEAN_TARGETS_QUERY, {**base, "actor": actor})
    answers = dict(zip(queries, wcl._query_many(code, list(queries.values()))))
    data = lambda k: (((answers[k]["reportData"]["report"] or {}).get("events") or {}).get("data") or []) if k in answers else []
    deaths = data("deaths")
    off_boss = None
    if "targets" in answers:
        entries = (((answers["targets"]["reportData"]["report"] or {}).get("table") or {}).get("data") or {}).get("entries") or []
        total = sum(e.get("total", 0) for e in entries)
        boss_dmg = sum(e.get("total", 0) for e in entries if e.get("type") == "Boss")
        off_boss = 100 * (1 - boss_dmg / total) if total else None
    return {"died": any(e.get("targetID") == actor for e in deaths),
            "raid_deaths": sum(1 for e in deaths if e.get("targetID") != actor),
            "avoidable_hits": avoidable_hits(boss, data("taken")) if avoid_ids else None,
            "off_boss_pct": off_boss, "utility": len(data("kicks")) + len(data("dispels"))}


def fetch_reference(wcl: WCLClient, encounter_id: int, boss: str, class_name: str, spec: str, metric: str, bracket: int,
                    progress: Callable[[str], None] = lambda m: None, difficulty: int = 5) -> dict:
    """The reference group for pulls of that difficulty (app/difficulty.py; Mythic unless said). Candidates: the best REF_POOL parses from the last REF_DAYS days (WCL lists
    them best first). Each one's kill is checked for signs of playing for the log (clean_play_flags);
    those clearly worse than the others on DROP_AT_FLAGS+ signals are left out, and the best REF_COUNT
    of the rest are kept. Returns {"format", "pool", "kept": [...], "dropped": [...]}."""
    since = (time.time() - REF_DAYS * 86400) * 1000
    picked = []
    for page in range(1, MAX_RANKING_PAGES + 1):
        data = wcl.query(RANKINGS_QUERY, {"encounter": encounter_id, "difficulty": difficulty,
                                          "className": wcl_name(class_name),
                                          "specName": wcl_name(spec), "metric": metric, "bracket": bracket, "page": page})
        ranks = (data["worldData"]["encounter"] or {}).get("characterRankings") or {}
        for r in ranks.get("rankings") or []:
            if r.get("startTime", 0) >= since and len(picked) < REF_POOL:
                picked.append(r)
        if len(picked) >= REF_POOL or not ranks.get("hasMorePages"):
            break
    def check(r) -> Optional[dict]:
        code, fid = r["report"]["code"], r["report"]["fightID"]
        try:
            details = _player_details(wcl, code, fid, r["name"])
            signals = _checks(wcl, code, fid, details["id"], boss, metric) if details else None
        except Exception as exc:          # a private/removed log: can't be checked, so not used
            logger.warning("Checking %s %s#%s failed: %s", r["name"], code, fid, exc)
            return None
        if not signals:
            return None
        signals["external_buffs"] = sum(b.get("applications") or 1 for b in r.get("externalBuffs") or [])
        stats = (details.get("combatantInfo") or {}).get("stats")
        return {"name": r["name"], "server": (r.get("server") or {}).get("name"),
                "region": (r.get("server") or {}).get("region"), "amount": r.get("amount"),
                "item_level": r.get("bracketData"), "duration": r.get("duration"), "start_time": r.get("startTime"),
                "report": code, "fight": fid, "signals": signals,
                "build": _build([(t["talentID"], t["points"]) for t in r.get("talents") or []], r.get("gear"), stats)}

    # Check in batches of CHECK_BATCH; stop once REF_COUNT clean ones are found (judged against all
    # checked so far) — usually well before REF_POOL. Each check is ~5 WCL points. A batch is exactly the
    # checks needed to reach the next stop check (the first REF_COUNT, then up to the next CHECK_BATCH),
    # run in parallel and kept in ranking order: the same candidates as one at a time, no extra points.
    cands, i = [], 0
    with ThreadPoolExecutor(max_workers=REF_READERS) as pool:
        while i < len(picked):
            if len(cands) >= REF_COUNT and len(cands) % CHECK_BATCH == 0:
                flags = clean_play_flags([c["signals"] for c in cands])
                if sum(1 for f in flags if len(f) < DROP_AT_FLAGS) >= REF_COUNT:
                    break
            n = REF_COUNT - len(cands) if len(cands) < REF_COUNT else CHECK_BATCH - len(cands) % CHECK_BATCH
            batch, start = picked[i:i + n], i
            futures = [pool.submit(check, r) for r in batch]
            for done, _ in enumerate(as_completed(futures), start + 1):
                progress(f"Checking top players' kills ({done}/{len(picked)})")
            cands += [c for c in (f.result() for f in futures) if c]
            i += len(batch)
    for c, flags in zip(cands, clean_play_flags([c["signals"] for c in cands])):
        c["flags"] = flags
    clean = [c for c in cands if len(c["flags"]) < DROP_AT_FLAGS]
    return {"format": REF_FORMAT, "pool": len(cands), "kept": clean[:REF_COUNT],
            "dropped": [c for c in cands if len(c["flags"]) >= DROP_AT_FLAGS]}


def _check_points(db, wcl: WCLClient, encounter_id: int, class_name: str, spec: str, metric: str) -> None:
    """Refuses to start when WCL's hourly points left are below what the run may cost (README "WCL cost"):
    POINTS_NEW_GROUP when the spec has no fresh reference group yet (any bracket), POINTS_RUN otherwise."""
    fresh = (db.query(ImproveReference).filter(ImproveReference.encounter_id == encounter_id, ImproveReference.class_name == class_name,
                                               ImproveReference.spec == spec, ImproveReference.metric == metric,
                                               ImproveReference.fetched_at >= datetime.utcnow() - timedelta(days=REF_REUSE_DAYS))
             .first())
    need = POINTS_RUN if fresh else POINTS_NEW_GROUP
    rl = wcl.query(RATE_LIMIT_QUERY)["rateLimitData"]
    left = rl["limitPerHour"] - rl["pointsSpentThisHour"]
    if left < need:
        raise ValueError(f"Not enough Warcraft Logs points: {left:.0f} of {rl['limitPerHour']} left this hour, and this run "
                         f"can cost up to ~{need}. They reset in {(rl.get('pointsResetIn') or 0) // 60 + 1} min — try again then.")


def run_analysis(db, raider_id: int, boss: str, progress: Callable[[str], None] = lambda m: None,
                 wcl: Optional[WCLClient] = None) -> dict:
    """The tab's result for one raider on one boss. Raises ValueError with a message for the tab when it
    can't be done (no pulls, too few top parses). The spec analysed is the one they played most in their
    latest MAX_PULLS pulls there (owner, 2026-11-02); only those pulls count. Tanks are compared on DPS
    (WCL ranks tanks by it) plus active mitigation up while tanking."""
    raider = db.get(Raider, raider_id)
    rows = (db.query(Fight, FightPlayer, Report).join(FightPlayer, FightPlayer.fight_id == Fight.id)
            .join(Report, Report.id == Fight.report_id)
            .filter(FightPlayer.raider_id == raider_id, Fight.boss_name == boss)
            .order_by(Report.report_date.desc(), Fight.start_time_ms.desc()).limit(MAX_PULLS).all())
    if not rows:
        raise ValueError(f"{raider.name} has no pulls on {boss}.")
    spec = main_spec([fp.spec or raider.spec_name for _, fp, _ in rows])
    fight, fp, report = next(r for r in rows if (r[1].spec or raider.spec_name) == spec)
    role = fp.role or raider.role
    if not (spec and raider.class_name and fight.encounter_id):
        raise ValueError("Their spec isn't known for that pull.")
    metric = "hps" if role == "healer" else "dps"
    wcl = wcl or WCLClient(settings.wcl_client_id, settings.wcl_client_secret, user_token=wcl_auth.get_user_token(),
                           cache=for_session(db), max_in_flight=IN_FLIGHT)
    _check_points(db, wcl, fight.encounter_id, raider.class_name, spec, metric)

    progress("Reading their build")
    me = _player_details(wcl, report.wcl_code, fight.wcl_fight_id, raider.name)
    if not me or not me.get("combatantInfo"):
        raise ValueError("Warcraft Logs has no talents/gear for them in their latest pull.")
    ci = me["combatantInfo"]
    item_level = (ci.get("stats") or {}).get("Item Level", {}).get("min") or me.get("maxItemLevel")
    player = _build([(t["id"], t["rank"]) for t in ci.get("talentTree") or []], ci.get("gear"), ci.get("stats"))

    brackets = wcl.query(BRACKETS_QUERY, {"encounter": fight.encounter_id})["worldData"]["encounter"]["zone"]["brackets"]
    bracket = bracket_for(item_level, brackets)
    lo = brackets["min"] + (bracket - 1) * brackets["bucket"]
    ref_row = (db.query(ImproveReference).filter_by(encounter_id=fight.encounter_id, class_name=raider.class_name,
                                                    spec=spec, metric=metric, bracket=bracket,
                                                    difficulty=fight.difficulty or MYTHIC).first())
    stored = json.loads(ref_row.refs) if ref_row else None
    if (not ref_row or ref_row.fetched_at < datetime.utcnow() - timedelta(days=REF_REUSE_DAYS)
            or not isinstance(stored, dict) or stored.get("format") != REF_FORMAT):
        progress("Finding the top players")
        refs = fetch_reference(wcl, fight.encounter_id, boss, raider.class_name, spec, metric, bracket, progress,
                               difficulty=fight.difficulty or MYTHIC)
        if not ref_row:
            ref_row = ImproveReference(encounter_id=fight.encounter_id, class_name=raider.class_name, spec=spec,
                                       metric=metric, bracket=bracket, difficulty=fight.difficulty or MYTHIC)
            db.add(ref_row)
        ref_row.fetched_at, ref_row.refs = datetime.utcnow(), json.dumps(refs)
        db.commit()
        stored = refs
    refs = [{**r, "build": _from_json(r["build"])} for r in stored["kept"]]
    if len(refs) < MIN_REFS:
        raise ValueError(f"Only {len(refs)} top {spec} {raider.class_name} parses on {boss} in the last {REF_DAYS} days "
                         f"at item level {lo}–{lo + brackets['bucket'] - 1}: too few to compare.")

    needed = set(player["talents"]) | {t for r in refs for t in r["build"]["talents"]}
    talents = game_data.talents_for(raider.class_name, spec, needed)
    build = compare_build(player, [r["build"] for r in refs], talents)
    rotation = _rotation(db, wcl, raider, boss, fight, report, ref_row, stored, progress, healer=metric == "hps", spec=spec,
                         tank=role == "tank")
    return {"boss": boss, "class": raider.class_name, "spec": spec, "metric": metric, "tank": role == "tank", "item_level": item_level,
            "bracket": [lo, lo + brackets["bucket"] - 1], "ref_days": REF_DAYS, "refs_fetched": ref_row.fetched_at.isoformat(timespec="minutes"),
            "from_pull": {"night": str(report.report_date.date()) if report.report_date else "", "pull": fight.pull_number},
            "references": [{k: r[k] for k in ("name", "server", "region", "amount", "item_level", "report", "fight", "start_time", "flags")}
                           for r in refs],
            "pool": stored["pool"],
            "dropped": [{k: r[k] for k in ("name", "server", "region", "amount", "report", "fight", "flags")} for r in stored["dropped"]],
            "build": build, "rotation": rotation}


def main_spec(specs: list) -> Optional[str]:
    """The spec played most (specs: latest pull first); a tie goes to the one played latest."""
    known = [s for s in specs if s]
    return max(dict.fromkeys(known), key=known.count) if known else None


def _rotation(db, wcl, raider, boss, fight, report, ref_row, stored, progress, healer: bool = False,
              spec: Optional[str] = None, tank: bool = False) -> dict:
    """Milestone 2: per phase, their median pull vs the references (app/rotation.py). Their pulls are
    stored per pull + phase; the references' windows are added to the stored reference group once."""
    mine = [window_from_json(w) for w in raider_windows(db, wcl, raider, boss, progress, healer, spec=spec)]
    horizons = {pid: phase_horizon([w for w in mine if w["phase"] == pid]) for pid in {w["phase"] for w in mine}}
    phases = sorted(pid for pid, h in horizons.items() if h)
    key = lambda pid: f"{pid}@{horizons[pid] // 1000}/{WINDOW_FORMAT}"   # stored per phase, horizon (s) and stats format
    todo = []
    for r in stored["kept"]:
        rot = r.setdefault("rotation", {})
        need = {p: horizons[p] for p in phases if key(p) not in rot or "_start" not in rot}
        if need:
            todo.append((r, need))

    def read(job):
        r, need = job
        try:
            return reference_windows(wcl, r, need, healer)
        except Exception as exc:
            logger.warning("Rotation of %s %s#%s failed: %s", r["name"], r["report"], r["fight"], exc)
            return {}

    # Several kills at once: each is a chain of dependent queries, so one at a time leaves the
    # IN_FLIGHT request slots mostly idle (the client's semaphore still caps the requests).
    with ThreadPoolExecutor(max_workers=REF_READERS) as pool:
        futures = {pool.submit(read, job): job for job in todo}
        for i, fut in enumerate(as_completed(futures), 1):
            progress(f"Reading top players' rotations ({i}/{len(todo)})")
            (r, need), got = futures[fut], fut.result()
            rot = r["rotation"]
            for pid in need:
                rot[key(pid)] = got.get(pid)          # None: that kill has no such phase / couldn't be read
            for k in ("_cast_times", "_start"):
                if k in got:
                    rot[k] = got[k]
    if todo:
        ref_row.refs = json.dumps(stored)
        db.commit()
    kept = stored["kept"]
    rot = lambda r: r.get("rotation") or {}
    cooldowns = infer_cooldowns([{int(k): v for k, v in rot(r)["_cast_times"].items()} for r in kept if rot(r).get("_cast_times")])
    # Offensive cooldowns only (owner, 2026-10-24): defensives and potions (the Defensives page's list) aren't Improve's business.
    defensive = {aid for (aid,) in db.query(TrackedAbility.ability_id)}
    cooldowns = {aid: ms for aid, ms in cooldowns.items() if aid not in defensive}
    names = names_from_casts(wcl, report.wcl_code)
    phase_names = {p.phase_id: p.name for p in db.query(EncounterPhase).filter_by(encounter_id=fight.encounter_id)}
    out = []
    for pid in phases:
        ref_wins = [window_from_json(rot(r)[key(pid)]) for r in kept if rot(r).get(key(pid))]
        cmp = compare_rotation([w for w in mine if w["phase"] == pid], ref_wins, names, skip=set(cooldowns) | defensive)
        if cmp:
            out.append({"phase": pid, "name": phase_names.get(pid, f"Phase {pid}"), "horizon_s": horizons[pid] // 1000, **cmp})
    # Cooldowns: over the whole pull (all its phases) vs the same length of the top players' kills.
    pulls: dict[int, dict] = {}
    for w in mine:
        p = pulls.setdefault(w["fight"], {"ms": w["pull_ms"], "casts": {}})
        for aid, n in w["casts"].items():
            p["casts"][aid] = p["casts"].get(aid, 0) + n
    cds = cooldown_rows(list(pulls.values()), [{"start": rot(r)["_start"], "cast_times": {int(k): v for k, v in rot(r)["_cast_times"].items()}}
                                              for r in kept if rot(r).get("_cast_times") and rot(r).get("_start")], cooldowns, names)
    # Abilities only the top players' (Chinese) logs name: English names from WCL's game data.
    unnamed = {r["ability"] for p in out for sec in p["rows"].values() for r in sec if r.get("ability") and r["label"].startswith("#")}
    unnamed |= {r["ability"] for r in cds if r["label"].startswith("#")}
    extra = english_names(wcl, unnamed)
    for r in [r for p in out for sec in p["rows"].values() for r in sec] + cds + [f for p in out for f in p["findings"]]:
        if r.get("ability") in extra:
            r["label"] = extra[r["ability"]]
    # Cooldown windows: what they press while their cooldowns are up vs outside (cached events, no new points).
    windows = ramp = None
    if healer and pulls:
        progress("Comparing ramp before the big raid hits")
        horizon = int(median(p["ms"] for p in pulls.values()))
        mine_ramp = raider_ramp(db, wcl, raider, set(pulls), cooldowns)
        refs_ramp = [h for h in (reference_ramp(wcl, r, horizon, cooldowns) for r in kept) if h]
        ramp = ramp_compare(mine_ramp, refs_ramp, {**names, **extra}, cooldowns) or None
        # A healer's HoTs on themselves aren't "their buffs": leave those auras out of the buff uptime rows.
        hot_ids = {a for h in mine_ramp for a in h["hots"]} | {a for rr in refs_ramp for h in rr for a in h["hots"]}
        for p in out:
            p["rows"]["buffs"] = [x for x in p["rows"]["buffs"] if x.get("ability") not in hot_ids]
            p["findings"] = [f for f in p["findings"] if not (f["kind"] == "buffs" and f.get("ability") in hot_ids)]
    dots = None
    if pulls:
        progress("Comparing when DoTs drop")
        horizon = int(median(p["ms"] for p in pulls.values()))
        refs_dots = [d for d in (reference_dot_gaps(wcl, r, horizon) for r in kept) if d]
        dots = dot_drop_compare(raider_dot_gaps(db, wcl, raider, set(pulls)), refs_dots, {**names, **extra},
                                skip=set(cooldowns)) or None
    if cooldowns and pulls and not healer:
        progress("Comparing cooldown windows")
        horizon = int(median(p["ms"] for p in pulls.values()))
        mine_cd = raider_cd_windows(db, wcl, raider, set(pulls), cooldowns, names)
        refs_cd = [w for w in (reference_cd_windows(wcl, r, horizon, cooldowns, names) for r in kept) if w]
        windows = cd_window_compare(mine_cd, refs_cd, cooldowns, names) or None
        if windows:          # defensives aren't Improve's business here either (as in casts per minute)
            windows["abilities"] = [a for a in windows["abilities"] if a["ability"] not in defensive]
    for r in ([] if not windows else [windows["share"], windows["capped"]] + windows["pool"] + windows["stacked"]
              + [x for a in windows["abilities"] for x in (a, a["inside"], a["outside"])]):
        if r and r.get("ability") in extra:
            r["label"] = extra[r["ability"]]
    # Tanks: active mitigation up while tanking (owner, 2026-11-02) — instead of its whole-pull uptime among
    # the buffs, which mostly says how much of the pull they held something.
    am = None
    am_spec = ACTIVE_MITIGATION.get((raider.class_name, spec), {}) if tank else {}
    am_ids = set(am_spec)
    if am_spec and pulls:
        progress("Comparing active mitigation while tanking")
        horizon = int(median(p["ms"] for p in pulls.values()))
        mine_am = raider_am(db, wcl, raider, set(pulls), am_spec)
        refs_am = [a for a in (reference_am(wcl, r, horizon, am_spec) for r in kept) if a]
        am = am_compare(mine_am, refs_am, {aid: name for aid, (name, _) in am_spec.items()}) or None
        for p in out:
            p["rows"]["buffs"] = [x for x in p["rows"]["buffs"] if x.get("ability") not in am_ids]
            p["findings"] = [f for f in p["findings"] if not (f["kind"] == "buffs" and f.get("ability") in am_ids)]
    if ramp:
        missing = english_names(wcl, {x["ability"] for h in ramp for x in h["rows"] if x.get("ability") and x["label"].startswith("#")}
                                | {h["hit"] for h in ramp if h["label"].startswith("#")})
        for h in ramp:
            h["label"] = missing.get(h["hit"], h["label"])
            for x in h["rows"]:
                if x.get("ability") in missing:
                    x["label"] = x["label"].replace(f"#{x['ability']}", missing[x["ability"]])
    if dots:
        missing = english_names(wcl, {d["ability"] for d in dots if d["label"].startswith("#")})
        for d in dots:
            d["label"] = missing.get(d["ability"], d["label"])
    return {"phases": out, "cooldowns": cds, "windows": windows, "ramp": ramp, "dots": dots, "am": am, "healer": healer, "tank": tank,
            "pulls": len(pulls),
            "horizon_s": round(median(p["ms"] for p in pulls.values()) / 1000) if pulls else None}


def interrupted_improve_analyses(db) -> int:
    """At startup: analyses still "queued"/"running" were cut off when the app closed (their thread is
    gone), so the tab would wait forever. Mark them failed with a message; what they had fetched is in
    the WCL cache, so Try again resumes cheaply.

    Hosted, another server's analysis may be running quite well: there only one silent on its progress
    for LEASE_S is cut off (ImproveQueue.fail_cut_off), and a queued one waits for a page to run it."""
    if store.hosted():
        return ImproveQueue.fail_cut_off(db)
    n = (db.query(ImproveAnalysis).filter(ImproveAnalysis.status.in_(("queued", "running")))
         .update({"status": "failed", "message": "Interrupted — the app was closed while this ran.",
                  "updated_at": datetime.utcnow()}, synchronize_session=False))
    db.commit()
    return n


class ImproveQueue:
    """One analysis at a time, on request. Waits while an import runs (imports come first). Each request
    keeps the guild it was made in, so switching guilds meanwhile doesn't move it."""

    def __init__(self, session_factory: Callable = session_for, analyse: Callable = run_analysis,
                 import_busy: Optional[Callable[[], bool]] = None):
        self._session_factory = session_factory
        self._analyse = analyse
        self._import_busy = import_busy
        self._pending: list[tuple[str, int, str]] = []
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._worker: Optional[threading.Thread] = None

    def enqueue(self, db, raider_id: int, boss: str, guild: Optional[str] = None) -> ImproveAnalysis:
        row = db.query(ImproveAnalysis).filter_by(raider_id=raider_id, boss_name=boss).first()
        if row and row.status in ("queued", "running"):
            return row
        if not row:
            row = ImproveAnalysis(raider_id=raider_id, boss_name=boss)
            db.add(row)
        row.status, row.message, row.updated_at = "queued", "Waiting to start", datetime.utcnow()
        db.commit()
        if store.hosted():
            return row       # nothing runs in the background there: the request that asked runs it (run_if_free)
        with self._lock:
            self._pending.append((guild or guilds.current_id(), raider_id, boss))
            if not self._worker or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._run, name="improve", daemon=True)
                self._worker.start()
        self._wake.set()
        return row

    def _busy(self) -> bool:
        if store.hosted():
            return False      # no waiting inside a request: an import on another server doesn't block this
        if self._import_busy:
            return self._import_busy()
        from app.services.import_queue import import_queue
        return import_queue.active()

    def _run(self) -> None:
        while True:
            with self._lock:
                job = self._pending.pop(0) if self._pending else None
                if job is None:
                    self._worker = None
                    return
            self.run_one(*job)

    # --- Hosted: an analysis runs inside the request that asks for it (app/routers/improve.py) ---

    CUT_OFF = ("Interrupted — the server stopped while this ran. "
               "Try again: what it had fetched is still cached.")

    @classmethod
    def fail_cut_off(cls, db) -> int:
        """Analyses silent on their progress for LEASE_S were cut off with their request: they failed,
        and trying again resumes on what they had fetched. Returns how many."""
        cut = db.query(ImproveAnalysis).filter(
            ImproveAnalysis.status == "running",
            ImproveAnalysis.updated_at < datetime.utcnow() - timedelta(seconds=LEASE_S)).all()
        for row in cut:
            row.status, row.message, row.updated_at = "failed", cls.CUT_OFF, datetime.utcnow()
        db.commit()
        return len(cut)

    @staticmethod
    def free_to_start(db) -> bool:
        """Is no analysis running on any server of the guild? One at a time: they are heavy, and each costs
        Warcraft Logs points."""
        return not db.query(ImproveAnalysis.id).filter(
            ImproveAnalysis.status == "running",
            ImproveAnalysis.updated_at >= datetime.utcnow() - timedelta(seconds=LEASE_S)).first()

    def run_if_free(self, guild: str, raider_id: int, boss: str) -> bool:
        """Run this raider's queued analysis on this boss now, here; False without running anything when
        another analysis is running on some server. The row is taken under a lock of the database, so two
        servers never run one each at once."""
        db = self._session_factory(guild)
        with store.advisory_lock("improve"):
            self.fail_cut_off(db)
            row = db.query(ImproveAnalysis).filter_by(raider_id=raider_id, boss_name=boss).first()
            if not row or row.status != "queued" or not self.free_to_start(db):
                return False
            row.status, row.message, row.updated_at = "running", "Starting", datetime.utcnow()
            db.commit()
        self.run_one(guild, raider_id, boss)
        return True

    def run_one(self, guild: str, raider_id: int, boss: str) -> None:
        db = self._session_factory(guild)
        try:
            row = db.query(ImproveAnalysis).filter_by(raider_id=raider_id, boss_name=boss).one()

            def progress(msg: str) -> None:
                row.status, row.message, row.updated_at = "running", msg, datetime.utcnow()
                db.commit()
            while self._busy():
                progress("Waiting for an import to finish")
                time.sleep(IMPORT_WAIT_S)
            progress("Starting")
            last_fight = (db.query(Fight.id).join(FightPlayer, FightPlayer.fight_id == Fight.id)
                          .filter(FightPlayer.raider_id == raider_id, Fight.boss_name == boss)
                          .order_by(Fight.id.desc()).first())
            try:
                result = self._analyse(db, raider_id, boss, progress)
                row.status, row.message, row.result = "done", None, json.dumps(result)
                row.last_fight_id = last_fight[0] if last_fight else None
            except ValueError as exc:
                row.status, row.message = "failed", str(exc)
            except Exception as exc:
                logger.exception("Improve analysis of raider %s on %s failed", raider_id, boss)
                db.rollback()
                row = db.query(ImproveAnalysis).filter_by(raider_id=raider_id, boss_name=boss).one()
                row.status, row.message = "failed", f"Something went wrong: {exc}"
            row.updated_at = datetime.utcnow()
            db.commit()
        finally:
            db.close()


improve_queue = ImproveQueue()
