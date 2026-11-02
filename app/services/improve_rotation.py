"""Improve tab, milestone 2 — fetching the per-phase window stats (see app/rotation.py for the rules).

Per pull or reference kill, for one player (all batched per log, and cached — finished logs don't change):
  - their casts (includeResources: energy at each cast), their buffs, their debuffs on enemies (by
    `source.name` — for enemy debuffs `sourceID` silently matches nothing), and the log's boss actors;
  - per phase window: WCL's Casts table (its own active time) and DamageDone table (damage per target),
    for that player only (`sourceID` + `viewBy: Source`; the table's ability list is cut short, so casts
    per ability come from the events).
Our raid's window stats are stored per raider + pull + phase (improve_pull_stats), so Update only
fetches new pulls; the references' are stored in their reference group.
"""
import json
from typing import Callable, Optional

from app.mechanics import pull_cutoffs
from app.models import Fight, FightPlayer, ImprovePullStats, Report
from app.rotation import (active_counts, am_stats, aura_spans, big_raid_hits, cd_window_stats, dot_gaps, energy_stats, intervals_up, mana_stats,
                          ramp_stats)
from app.services.wcl import WCLClient

MIN_PULL_MS = 30_000          # pulls shorter than this aren't used (owner's rule)
MAX_PULLS = 30                # only their latest 30 pulls on the boss (owner, 2026-10-24: stable median, how they play now,
                              # a third of the WCL cost on a 100-pull progression boss)

# Whole-raid table for one window: every player's entry (active time, damage / healing with targets) in
# one answer, so every raider analysed on the same pull reads it from the cache — it costs the same as a
# one-player table (measured 2026-10-24: 1 point either way).
ROT_TABLE_QUERY = """
query RotRaidTable($code: String!, $fightIds: [Int]!, $dataType: TableDataType!, $start: Float!, $end: Float!) {
  reportData { report(code: $code) { table(fightIDs: $fightIds, dataType: $dataType, startTime: $start, endTime: $end) } }
}
"""
PLAYERS_QUERY = """
query RotPlayers($code: String!) {
  reportData { report(code: $code) { masterData { actors(type: "Player") { id name } } } }
}
"""
ROT_CASTS_QUERY = """
query RotCasts($code: String!, $fightIds: [Int]!, $actor: Int!, $startTime: Float) {
  reportData { report(code: $code) { events(fightIDs: $fightIds, dataType: Casts, sourceID: $actor, includeResources: true, limit: 10000, startTime: $startTime) { data nextPageTimestamp } } }
}
"""
ROT_BUFFS_QUERY = """
query RotBuffs($code: String!, $fightIds: [Int]!, $actor: Int!, $startTime: Float) {
  reportData { report(code: $code) { events(fightIDs: $fightIds, dataType: Buffs, sourceID: $actor, limit: 10000, startTime: $startTime) { data nextPageTimestamp } } }
}
"""
ROT_DEBUFFS_QUERY = """
query RotDebuffs($code: String!, $fightIds: [Int]!, $filter: String!, $startTime: Float) {
  reportData { report(code: $code) { events(fightIDs: $fightIds, dataType: Debuffs, hostilityType: Enemies, filterExpression: $filter, limit: 10000, startTime: $startTime) { data nextPageTimestamp } } }
}
"""
HEAL_BUFFS_QUERY = """
query RotHealBuffs($code: String!, $fightIds: [Int]!, $filter: String!, $startTime: Float) {
  reportData { report(code: $code) { events(fightIDs: $fightIds, dataType: Buffs, filterExpression: $filter, limit: 10000, startTime: $startTime) { data nextPageTimestamp } } }
}
"""
RAID_TAKEN_QUERY = """
query RotRaidTaken($code: String!, $fightIds: [Int]!, $startTime: Float) {
  reportData { report(code: $code) { events(fightIDs: $fightIds, dataType: DamageTaken, hostilityType: Friendlies, filterExpression: "source.type = \\"NPC\\"", limit: 10000, startTime: $startTime) { data nextPageTimestamp } } }
}
"""
PLAYER_DETAILS_QUERY = """
query RotDetails($code: String!, $fightIds: [Int]!) {
  reportData { report(code: $code) { playerDetails(fightIDs: $fightIds) } }
}
"""
BOSS_ACTORS_QUERY = """
query BossActors($code: String!) {
  reportData { report(code: $code) { masterData { actors(type: "NPC") { id gameID name subType } } } }
}
"""


def phase_windows(phase_starts: list, start: int, end: int) -> list[tuple]:
    """[(phase id, start, end)] for a pull or kill from start to end: each phase up to the next one. A phase
    the fight returns to (Sszorak goes P1, P2, P1, P2...) counts only its first stretch: one window per phase."""
    marks = sorted((s, pid) for pid, s in phase_starts or [] if s < end) or [(start, 1)]
    if marks[0][0] > start:
        marks.insert(0, (start, 1))
    out = []
    for i, (s, pid) in enumerate(marks):
        e = min(marks[i + 1][0], end) if i + 1 < len(marks) else end
        if e > s and pid not in {p for p, _, _ in out}:
            out.append((pid, max(s, start), e))
    return out


def _actor_ids(wcl: WCLClient, code: str, fids: list[int], name: str) -> dict[int, int]:
    """{fight id: the player's actor id} — from the log's player list (one cached query per log; a
    player's actor id is the same in every fight of a log). Per-fight playerDetails cost 1 point a pull."""
    data = wcl.query(PLAYERS_QUERY, {"code": code}, cache_report=code)
    actor = next((a["id"] for a in ((data["reportData"]["report"] or {}).get("masterData") or {}).get("actors") or []
                  if a.get("name") == name), None)
    return {fid: actor for fid in fids} if actor is not None else {}


REZ_MARGIN_MS = 1000          # a cast this long after their death = they were back up (battle rez, Reincarnation)


def own_death_cut(deaths: list[int], casts: list[int], end: int) -> int:
    """Where a pull stops counting for one player: their first death (before `end`) they never cast again
    after — dead time isn't poor play (owner, 2026-11-02). A death they were rezzed from doesn't cut it."""
    for t in sorted(deaths):
        if t < end and not any(t + REZ_MARGIN_MS < c <= end for c in casts):
            return t
    return end


def improve_ends(db, wcl: WCLClient, raider, rows: list[tuple]) -> dict[int, int]:
    """{fight id: end ms} for our raider's pulls, rows = [(Fight, log code)]: where the pull was lost
    (pull_cutoffs: 2nd death or a wipe trigger), or earlier at their own death if they weren't rezzed.
    Rezzed or not comes from their casts (M2's cached events: no new points)."""
    from app.models import Death
    cutoff = pull_cutoffs(db, [f.id for f, _ in rows])
    ends = {f.id: min(f.end_time_ms, cutoff.get(f.id, f.end_time_ms)) for f, _ in rows}
    deaths: dict[int, list[int]] = {}
    for fid, t in (db.query(Death.fight_id, Death.time_ms)
                   .filter(Death.raider_id == raider.id, Death.fight_id.in_(list(ends)), Death.death_order >= 1)):
        if t < ends[fid]:
            deaths.setdefault(fid, []).append(t)
    by_code: dict[str, list] = {}
    for f, code in rows:
        if f.id in deaths:
            by_code.setdefault(code, []).append(f)
    for code, fights in by_code.items():
        actors = _actor_ids(wcl, code, [f.wcl_fight_id for f in fights], raider.name)
        raw = fight_events(wcl, code, {f.wcl_fight_id: (actors[f.wcl_fight_id], raider.name) for f in fights if f.wcl_fight_id in actors})
        for f in fights:
            casts = [c["timestamp"] for c in raw.get(f.wcl_fight_id, {}).get("casts", [])]
            ends[f.id] = own_death_cut(deaths[f.id], casts, ends[f.id])
    return ends


def fight_events(wcl: WCLClient, code: str, jobs: dict[int, tuple]) -> dict[int, dict]:
    """One player's raw events in several fights of one log, batched (and cached): jobs = {fight id:
    (actor, name, ...)}. Returns {fight id: {"casts": finished casts, "buffs", "debuffs", "bosses": boss
    actor ids, "units": {boss actor id: (game id, name)}}}."""
    fids = list(jobs)
    by_fight = lambda evs: {fid: [e for e in evs if e.get("fight") == fid] for fid in fids}
    casts = by_fight(wcl._paged_events_per_fight(ROT_CASTS_QUERY, {fid: {"code": code, "fightIds": [fid], "actor": jobs[fid][0]} for fid in fids}))
    buffs = by_fight(wcl._paged_events_per_fight(ROT_BUFFS_QUERY, {fid: {"code": code, "fightIds": [fid], "actor": jobs[fid][0]} for fid in fids}))
    debuffs = by_fight(wcl._paged_events_per_fight(ROT_DEBUFFS_QUERY, {
        fid: {"code": code, "fightIds": [fid], "filter": 'source.name = "{}"'.format(jobs[fid][1].replace('"', '\\"'))} for fid in fids}))
    md = wcl.query(BOSS_ACTORS_QUERY, {"code": code}, cache_report=code)
    units = {a["id"]: (a.get("gameID"), a.get("name")) for a in ((md["reportData"]["report"] or {}).get("masterData") or {}).get("actors") or []
             if a.get("subType") == "Boss"}
    return {fid: {"casts": [e for e in casts[fid] if e.get("type") == "cast"], "buffs": buffs[fid], "debuffs": debuffs[fid],
                  "bosses": set(units), "units": units}
            for fid in fids}


def fights_stats(wcl: WCLClient, code: str, jobs: dict[int, tuple], healer: bool = False) -> dict[int, dict]:
    """Window stats for one player in several fights of one log, all batched: jobs = {fight id: (actor,
    name, [(phase, start, end), ...])}. Returns {fight id: {phase: window stats, "_cast_times": {ability:
    [ms, ...]} over the whole fight}} (app/rotation.py's window shape)."""
    fids = list(jobs)
    raw = fight_events(wcl, code, jobs)
    casts = {fid: raw[fid]["casts"] for fid in fids}
    buffs = {fid: raw[fid]["buffs"] for fid in fids}
    debuffs = {fid: raw[fid]["debuffs"] for fid in fids}
    bosses = next(iter(raw.values()))["bosses"] if raw else set()
    output = "Healing" if healer else "DamageDone"
    table_jobs = [(fid, pid, kind) for fid in fids for pid, _, _ in jobs[fid][2] for kind in ("Casts", output)]
    window_of = {(fid, pid): (ws, we) for fid in fids for pid, ws, we in jobs[fid][2]}
    answers = wcl._query_many(code, [(ROT_TABLE_QUERY, {"code": code, "fightIds": [fid], "dataType": kind,
                                                       "start": window_of[(fid, pid)][0], "end": window_of[(fid, pid)][1]})
                                     for fid, pid, kind in table_jobs])
    entry = lambda data, fid: next((e for e in (((data["reportData"]["report"] or {}).get("table") or {}).get("data") or {}).get("entries") or []
                                    if e.get("id") == jobs[fid][0] or e.get("name") == jobs[fid][1]), {})
    tables = {(fid, pid, kind): entry(a, fid) for (fid, pid, kind), a in zip(table_jobs, answers)}
    out = {}
    for fid in fids:
        actor = jobs[fid][0]
        done = casts[fid]
        res = {}
        for pid, ws, we in jobs[fid][2]:
            counts: dict[int, int] = {}
            for c in done:
                if ws <= c["timestamp"] <= we:
                    counts[c["abilityGameID"]] = counts.get(c["abilityGameID"], 0) + 1
            dmg = tables[(fid, pid, output)]
            res[pid] = {"ms": we - ws, "active_ms": tables[(fid, pid, "Casts")].get("activeTime") or 0, "casts": counts,
                        "damage": dmg.get("total") or 0,
                        "boss_damage": sum(t.get("total", 0) for t in dmg.get("targets") or [] if t.get("type") == "Boss"),
                        # Their own buffs only: WCL's Buffs `sourceID` returns every buff *on* them (Ebon Might,
                        # Time Warp, ...), which is the raid's comp, not their play.
                        "buffs": intervals_up(buffs[fid], (ws, we), keep=lambda b: b.get("targetID") == actor and b.get("sourceID") == actor),
                        "dots": intervals_up(debuffs[fid], (ws, we), keep=lambda d: d.get("targetID") in bosses, per_target=True),
                        "energy": energy_stats(done, (ws, we))}
            if healer:       # effective healing and overheal from WCL's Healing table; mana from the casts
                res[pid].update({"healing": dmg.get("total") or 0, "overheal": dmg.get("overheal") or 0,
                                 "mana": mana_stats(done, (ws, we)), "damage": 0, "boss_damage": 0})
        times: dict[int, list[int]] = {}
        for c in done:
            times.setdefault(c["abilityGameID"], []).append(c["timestamp"])
        res["_cast_times"] = times
        out[fid] = res
    return out


def names_from_casts(wcl: WCLClient, code: str) -> dict:
    """Ability names (the log's masterData, in its language)."""
    md = wcl.query("query($code: String!) { reportData { report(code: $code) { masterData { abilities { gameID name } } } } }",
                   {"code": code}, cache_report=code)
    return {a["gameID"]: a["name"] for a in md["reportData"]["report"]["masterData"]["abilities"]}


def english_names(wcl: WCLClient, ids) -> dict:
    """Names for abilities our own log doesn't name (e.g. seen only in a top player's Chinese log):
    WCL's game data, English. One light query per id; few are needed."""
    out = {}
    for aid in ids:
        try:
            a = (wcl.query(f"{{ gameData {{ ability(id: {int(aid)}) {{ name }} }} }}", cache_report="game-data") or {}).get("gameData", {}).get("ability")
        except Exception:
            a = None
        if a and a.get("name"):
            out[aid] = a["name"]
    return out


def raider_windows(db, wcl: WCLClient, raider, boss: str, progress: Callable[[str], None] = lambda m: None,
                   healer: bool = False, spec: Optional[str] = None) -> list[dict]:
    """Our raider's window stats for every pull on the boss, each with its "fight" and "pull_ms" (stored
    per pull + phase; only pulls not stored yet are fetched, batched per log). Only pulls played as `spec`
    (owner, 2026-11-02: a Guardian night of a Balance druid is its own analysis); without a spec, pulls
    they tanked are left out. Pulls under MIN_PULL_MS too; each is cut where it was lost (2nd death or a wipe trigger)."""
    rows = (db.query(Fight, Report.wcl_code, FightPlayer.role, FightPlayer.spec).join(Report, Report.id == Fight.report_id)
            .join(FightPlayer, FightPlayer.fight_id == Fight.id)
            .filter(FightPlayer.raider_id == raider.id, Fight.boss_name == boss)
            .order_by(Report.report_date.desc(), Fight.start_time_ms.desc()).all())
    played = lambda role, fp_spec: (fp_spec or raider.spec_name) == spec if spec else role != "tank"
    rows = [(f, code, role) for f, code, role, fp_spec in rows if played(role, fp_spec)]
    # Their latest MAX_PULLS pulls of at least MIN_PULL_MS, each up to where it stops counting (improve_ends);
    # read in chunks so their own deaths are only checked in pulls that can be used.
    ends, kept, i = {}, [], 0
    while len(kept) < MAX_PULLS and i < len(rows):
        chunk, i = rows[i:i + MAX_PULLS - len(kept)], i + MAX_PULLS - len(kept)
        ends.update(improve_ends(db, wcl, raider, [(f, code) for f, code, _ in chunk]))
        kept += [(f, code, role) for f, code, role in chunk if ends[f.id] - f.start_time_ms >= MIN_PULL_MS]
    rows = kept
    stored: dict[int, dict] = {}
    for st in db.query(ImprovePullStats).filter_by(raider_id=raider.id):
        stored.setdefault(st.fight_id, {})[st.phase] = json.loads(st.stats)
    # Stored stats of pulls no longer among their latest MAX_PULLS aren't used again: drop them (no bloat).
    keep_ids = {f.id for f, _, _ in rows}
    old = [fid for fid in stored if fid not in keep_ids]
    if old:
        db.query(ImprovePullStats).filter(ImprovePullStats.raider_id == raider.id, ImprovePullStats.fight_id.in_(old),
                                          ImprovePullStats.fight_id.in_(db.query(Fight.id).filter(Fight.boss_name == boss))
                                          ).delete(synchronize_session=False)
        db.commit()
    out, todo = [], {}
    for f, code, role in rows:
        end = ends[f.id]
        wins = phase_windows(json.loads(f.phase_starts or "[]"), f.start_time_ms, end)
        have = stored.get(f.id, {})
        if wins and all(pid in have and have[pid].get("end") == e for pid, _, e in wins):
            out += [{**have[pid], "phase": pid, "fight": f.id, "pull_ms": end - f.start_time_ms} for pid, _, _ in wins]
        else:
            todo.setdefault(code, []).append((f, wins, end))
    for n, (code, pulls) in enumerate(todo.items(), 1):
        progress(f"Reading their pulls (log {n}/{len(todo)}, {len(pulls)} pulls)")
        actors = _actor_ids(wcl, code, [f.wcl_fight_id for f, _, _ in pulls], raider.name)
        jobs = {f.wcl_fight_id: (actors[f.wcl_fight_id], raider.name, wins) for f, wins, _ in pulls if f.wcl_fight_id in actors}
        got = fights_stats(wcl, code, jobs, healer) if jobs else {}
        for f, wins, end in pulls:
            if f.wcl_fight_id not in got:
                continue
            db.query(ImprovePullStats).filter_by(raider_id=raider.id, fight_id=f.id).delete()
            for pid, _, e in wins:
                row = {**got[f.wcl_fight_id][pid], "end": e}
                db.add(ImprovePullStats(raider_id=raider.id, fight_id=f.id, phase=pid, stats=json.dumps(row)))
                out.append({**row, "phase": pid, "fight": f.id, "pull_ms": end - f.start_time_ms})
        db.commit()
    return out


def reference_windows(wcl: WCLClient, ref: dict, phases: dict, healer: bool = False) -> dict:
    """A reference kill's window stats for the given phases — {phase: horizon ms}: the first `horizon` ms
    of that phase (as long as our raider's pulls typically last in it) — plus its cast times and start."""
    code, fid = ref["report"], ref["fight"]
    info = wcl.query("query($code: String!, $f: [Int]!) { reportData { report(code: $code) { fights(fightIDs: $f) { startTime endTime phaseTransitions { id startTime } } } } }",
                     {"code": code, "f": [fid]}, cache_report=code)["reportData"]["report"]["fights"][0]
    wins = [(pid, s, min(e, s + phases[pid])) for pid, s, e in
            phase_windows([[p["id"], p["startTime"]] for p in info.get("phaseTransitions") or []], info["startTime"], info["endTime"])
            if pid in phases]
    actor = _actor_ids(wcl, code, [fid], ref["name"]).get(fid)
    if actor is None or not wins:
        return {}
    return {**fights_stats(wcl, code, {fid: (actor, ref["name"], wins)}, healer)[fid], "_start": info["startTime"]}


def _auras(raw: dict, actor: int) -> dict:
    """Their own buffs and their debuffs on bosses, as spans (app.rotation.aura_spans)."""
    spans = aura_spans(raw["buffs"], keep=lambda b: b.get("targetID") == actor and b.get("sourceID") == actor)
    for aid, sp in aura_spans(raw["debuffs"], keep=lambda d: d.get("targetID") in raw["bosses"]).items():
        spans.setdefault(aid, []).extend(sp)
    return spans


def raider_cd_windows(db, wcl: WCLClient, raider, fight_ids: set, cooldowns: dict, names: dict) -> list[dict]:
    """Cooldown-window stats for each of our raider's pulls (whole pull, up to where it was lost) —
    from the events M2 already fetched (cached), so no new WCL points."""
    rows = (db.query(Fight, Report.wcl_code).join(Report, Report.id == Fight.report_id).filter(Fight.id.in_(fight_ids)).all())
    ends = improve_ends(db, wcl, raider, rows)
    by_code: dict[str, list] = {}
    for f, code in rows:
        by_code.setdefault(code, []).append(f)
    out = []
    for code, fights in by_code.items():
        actors = _actor_ids(wcl, code, [f.wcl_fight_id for f in fights], raider.name)
        raw = fight_events(wcl, code, {f.wcl_fight_id: (actors[f.wcl_fight_id], raider.name) for f in fights if f.wcl_fight_id in actors})
        for f in fights:
            if f.wcl_fight_id not in raw:
                continue
            end = ends[f.id]
            out.append(cd_window_stats(raw[f.wcl_fight_id]["casts"], _auras(raw[f.wcl_fight_id], actors[f.wcl_fight_id]),
                                       cooldowns, names, (f.start_time_ms, end)))
    return out


def reference_cd_windows(wcl: WCLClient, ref: dict, horizon: int, cooldowns: dict, names: dict) -> Optional[dict]:
    """The same for a top player's kill, over its first `horizon` ms (as long as our raider's pulls last)."""
    code, fid = ref["report"], ref["fight"]
    start = ((ref.get("rotation") or {}).get("_start"))
    actor = _actor_ids(wcl, code, [fid], ref["name"]).get(fid)
    if actor is None or start is None:
        return None
    raw = fight_events(wcl, code, {fid: (actor, ref["name"])})[fid]
    return cd_window_stats(raw["casts"], _auras(raw, actor), cooldowns, names, (start, start + horizon))


def raider_dot_gaps(db, wcl: WCLClient, raider, fight_ids: set) -> list[dict]:
    """DoT drops on the boss units in each of our raider's pulls (up to where it was lost) — cached events, no new points."""
    rows = (db.query(Fight, Report.wcl_code).join(Report, Report.id == Fight.report_id).filter(Fight.id.in_(fight_ids)).all())
    ends = improve_ends(db, wcl, raider, rows)
    by_code: dict[str, list] = {}
    for f, code in rows:
        by_code.setdefault(code, []).append(f)
    out = []
    for code, fights in by_code.items():
        actors = _actor_ids(wcl, code, [f.wcl_fight_id for f in fights], raider.name)
        raw = fight_events(wcl, code, {f.wcl_fight_id: (actors[f.wcl_fight_id], raider.name) for f in fights if f.wcl_fight_id in actors})
        for f in fights:
            if f.wcl_fight_id in raw:
                r = raw[f.wcl_fight_id]
                out.append(dot_gaps(r["debuffs"], r["casts"], r["units"], (f.start_time_ms, ends[f.id])))
    return out


def reference_dot_gaps(wcl: WCLClient, ref: dict, horizon: int) -> Optional[dict]:
    """The same for a top player's kill, over its first `horizon` ms."""
    code, fid = ref["report"], ref["fight"]
    start = (ref.get("rotation") or {}).get("_start")
    actor = _actor_ids(wcl, code, [fid], ref["name"]).get(fid)
    if actor is None or start is None:
        return None
    raw = fight_events(wcl, code, {fid: (actor, ref["name"])})[fid]
    return dot_gaps(raw["debuffs"], raw["casts"], raw["units"], (start, start + horizon))


def _players(wcl: WCLClient, code: str, fids: list[int]) -> dict[int, set]:
    """{fight id: every player's actor id} (playerDetails, batched and cached)."""
    answers = wcl._query_many(code, [(PLAYER_DETAILS_QUERY, {"code": code, "fightIds": [fid]}) for fid in fids])
    out = {}
    for fid, data in zip(fids, answers):
        details = ((data["reportData"]["report"] or {}).get("playerDetails") or {}).get("data", {}).get("playerDetails", {})
        out[fid] = {p["id"] for g in details.values() for p in g}
    return out


def _ramp_for(wcl: WCLClient, code: str, jobs: dict[int, tuple], cooldowns: dict) -> dict[int, list[dict]]:
    """Ramp stats per big hit for one healer in several fights of a log: jobs = {fight id: (actor, name,
    start, end)} — the window to look in. Raid damage taken and their HoTs/shields on anyone (by name)."""
    fids = list(jobs)
    raw = fight_events(wcl, code, {fid: jobs[fid][:2] for fid in fids})
    hots = wcl._paged_events_per_fight(HEAL_BUFFS_QUERY, {
        fid: {"code": code, "fightIds": [fid], "filter": 'source.name = "{}"'.format(jobs[fid][1].replace('"', '\\"'))} for fid in fids})
    taken = wcl._paged_events_per_fight(RAID_TAKEN_QUERY, {fid: {"code": code, "fightIds": [fid]} for fid in fids})
    players = _players(wcl, code, fids)
    from app.services.ingestion import WIPE_ABILITY_IDS
    out = {}
    for fid in fids:
        actor, _, start, end = jobs[fid]
        hits = big_raid_hits([e for e in taken if e.get("fight") == fid], players.get(fid, set()), start, end, skip=WIPE_ABILITY_IDS)
        mine_hots = [e for e in hots if e.get("fight") == fid and e.get("sourceID") == actor]
        # HoTs / shields = auras they put on other players (self-only buffs like Lycara's Teachings aren't).
        raid_auras = {e["abilityGameID"] for e in mine_hots if e["type"] == "applybuff" and e.get("targetID") != actor}
        mine_hots = [e for e in mine_hots if e["abilityGameID"] in raid_auras]
        out[fid] = ramp_stats(raw[fid]["casts"], active_counts(mine_hots, [t for _, t in hits]), cooldowns, hits)
    return out


def raider_ramp(db, wcl: WCLClient, raider, fight_ids: set, cooldowns: dict) -> list[dict]:
    """Our healer's ramp stats for every big hit in their pulls (each pull up to where it was lost)."""
    rows = db.query(Fight, Report.wcl_code).join(Report, Report.id == Fight.report_id).filter(Fight.id.in_(fight_ids)).all()
    ends = improve_ends(db, wcl, raider, rows)
    by_code: dict[str, list] = {}
    for f, code in rows:
        by_code.setdefault(code, []).append(f)
    out = []
    for code, fights in by_code.items():
        actors = _actor_ids(wcl, code, [f.wcl_fight_id for f in fights], raider.name)
        jobs = {f.wcl_fight_id: (actors[f.wcl_fight_id], raider.name, f.start_time_ms, ends[f.id])
                for f in fights if f.wcl_fight_id in actors}
        for hits in _ramp_for(wcl, code, jobs, cooldowns).values():
            out += hits
    return out


def reference_ramp(wcl: WCLClient, ref: dict, horizon: int, cooldowns: dict) -> list[dict]:
    """A top healer's ramp stats for the big hits in the first `horizon` ms of their kill."""
    code, fid = ref["report"], ref["fight"]
    start = (ref.get("rotation") or {}).get("_start")
    actor = _actor_ids(wcl, code, [fid], ref["name"]).get(fid)
    if actor is None or start is None:
        return []
    return _ramp_for(wcl, code, {fid: (actor, ref["name"], start, start + horizon)}, cooldowns)[fid]


# Tanks: enemy melee swings on them (ability 1, any outcome). For DamageTaken `sourceID` is the player.
TANK_MELEE_QUERY = """
query TankMelee($code: String!, $fightIds: [Int]!, $actor: Int!, $startTime: Float) {
  reportData { report(code: $code) { events(fightIDs: $fightIds, dataType: DamageTaken, sourceID: $actor, filterExpression: "ability.id = 1", limit: 10000, startTime: $startTime) { data nextPageTimestamp } } }
}
"""


def _am_for(wcl: WCLClient, code: str, jobs: dict[int, tuple], am: dict) -> dict[int, dict]:
    """AM stats (app.rotation.am_stats) for one tank in several fights of a log: jobs = {fight id: (actor,
    name, start, end)}. Their buffs are M2's cached events; the melee taken is one new batched fetch."""
    fids = list(jobs)
    raw = fight_events(wcl, code, {fid: jobs[fid][:2] for fid in fids})
    melee = wcl._paged_events_per_fight(TANK_MELEE_QUERY, {fid: {"code": code, "fightIds": [fid], "actor": jobs[fid][0]} for fid in fids})
    return {fid: am_stats(raw[fid]["buffs"], raw[fid]["casts"], jobs[fid][0],
                          [e for e in melee if e.get("fight") == fid and e.get("targetID") == jobs[fid][0]], jobs[fid][2:4], am)
            for fid in fids}


def raider_am(db, wcl: WCLClient, raider, fight_ids: set, am: dict) -> list[dict]:
    """Our tank's AM stats for each pull (up to where it was lost)."""
    rows = db.query(Fight, Report.wcl_code).join(Report, Report.id == Fight.report_id).filter(Fight.id.in_(fight_ids)).all()
    ends = improve_ends(db, wcl, raider, rows)
    by_code: dict[str, list] = {}
    for f, code in rows:
        by_code.setdefault(code, []).append(f)
    out = []
    for code, fights in by_code.items():
        actors = _actor_ids(wcl, code, [f.wcl_fight_id for f in fights], raider.name)
        jobs = {f.wcl_fight_id: (actors[f.wcl_fight_id], raider.name, f.start_time_ms, ends[f.id])
                for f in fights if f.wcl_fight_id in actors}
        out += list(_am_for(wcl, code, jobs, am).values()) if jobs else []
    return out


def reference_am(wcl: WCLClient, ref: dict, horizon: int, am: dict) -> Optional[dict]:
    """A top tank's AM stats over the first `horizon` ms of their kill."""
    code, fid = ref["report"], ref["fight"]
    start = (ref.get("rotation") or {}).get("_start")
    actor = _actor_ids(wcl, code, [fid], ref["name"]).get(fid)
    if actor is None or start is None:
        return None
    return _am_for(wcl, code, {fid: (actor, ref["name"], start, start + horizon)}, am)[fid]
