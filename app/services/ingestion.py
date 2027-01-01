import json as _json
import logging
import re
from bisect import bisect_left
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session

from app.mechanics import (BOSS_MECHANICS, IGNORED_BOSSES, WIPE_TRIGGERS, carrier_hits, collisions, mechanic_for, tracked_on,
                           ADD_POSITIONS_BEFORE_MS, NPCS_TOGETHER_MS, ORB_POSITIONS_BEFORE_MS, PullLoss, blast_yd, cast_trigger_at, merge_losses, orb_bursts,
                           orb_pull_lost, pull_lost)
from app.models import (
    CastEvent,
    Death,
    EncounterPhase,
    Fight,
    FightPlayer,
    ImprovePullStats,
    KillParse,
    MechanicEvent,
    UtilityEvent,
    Raider,
    RaiderStatus,
    Report,
    Tier,
    TrackedAbility,
    WipeBlame,
)
from app.services import wcl_auth
from app.services.manual_blames import sync_manual_blames
from app.services.raider_names import current_name, load_renames
from app.services.wcl import WCLClient
from app.services.wcl_cache import for_session
from app.config import settings
from app.death_limit import MAX_DEATH_LIMIT
from app import difficulty

logger = logging.getLogger(__name__)

SPIRIT_OF_REDEMPTION_BUFF_ID = 27827   # counted as a death, but not toward the 2 that lose a pull — see step 7
# Deaths to these are raid wipes, not mistakes: flagged is_wipe_wipe (left out of death counts).
WIPE_ABILITY_IDS = {
    1301007,   # Unchecked Rage (Ula'tek) — owner's rule, 2026-10-22
}

WCL_CODE_RE = re.compile(r"(?:warcraftlogs\.com/reports/)?([A-Za-z0-9]{16})")


def _extract_code(url_or_code: str) -> str:
    m = WCL_CODE_RE.search(url_or_code.strip())
    if not m:
        raise ValueError(f"Cannot find a WCL report code in: {url_or_code!r}")
    return m.group(1)


def _wcl_class_to_display(subtype: str) -> str:
    mapping = {
        "DeathKnight": "Death Knight",
        "DemonHunter": "Demon Hunter",
        "Evoker": "Evoker",
        "Druid": "Druid",
        "Hunter": "Hunter",
        "Mage": "Mage",
        "Monk": "Monk",
        "Paladin": "Paladin",
        "Priest": "Priest",
        "Rogue": "Rogue",
        "Shaman": "Shaman",
        "Warlock": "Warlock",
        "Warrior": "Warrior",
    }
    return mapping.get(subtype, subtype)


_TANK_SPECS = {"Protection", "Blood", "Vengeance", "Guardian", "Brewmaster"}
_HEALER_SPECS = {"Holy", "Discipline", "Restoration", "Mistweaver", "Preservation"}


def _parse_role_from_icon(icon: Optional[str]):
    """Return (spec_name, role) from a WCL actor icon like 'Warrior-Protection'."""
    if not icon or "-" not in icon:
        return None, None
    spec = icon.split("-", 1)[1]
    if spec in _TANK_SPECS:
        return spec, "tank"
    if spec in _HEALER_SPECS:
        return spec, "healer"
    return spec, "dps"


def _get_or_create_tier(db: Session, zone_id: int, zone_name: str) -> Tier:
    tier = db.query(Tier).filter(Tier.wcl_zone_id == zone_id).first()
    if tier:
        return tier
    has_current = db.query(Tier).filter(Tier.is_current == True).first()
    tier = Tier(
        name=zone_name,
        wcl_zone_id=zone_id,
        is_current=(has_current is None),
    )
    db.add(tier)
    db.flush()
    return tier


def _by_fight(events) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {}
    for ev in events if isinstance(events, list) else []:   # not a list: e.g. a mocked client in tests
        out.setdefault(ev.get("fight"), []).append(ev)
    return out


def _delete_report(code: str, db: Session) -> None:
    report = db.query(Report).filter(Report.wcl_code == code).first()
    if not report:
        return
    fight_ids = [f.id for f in db.query(Fight.id).filter(Fight.report_id == report.id).all()]
    if fight_ids:
        db.query(MechanicEvent).filter(MechanicEvent.fight_id.in_(fight_ids)).delete(synchronize_session=False)
        db.query(WipeBlame).filter(WipeBlame.fight_id.in_(fight_ids)).delete(synchronize_session=False)
        db.query(ImprovePullStats).filter(ImprovePullStats.fight_id.in_(fight_ids)).delete(synchronize_session=False)
        db.query(UtilityEvent).filter(UtilityEvent.fight_id.in_(fight_ids)).delete(synchronize_session=False)
        db.query(FightPlayer).filter(FightPlayer.fight_id.in_(fight_ids)).delete(synchronize_session=False)
        db.query(KillParse).filter(KillParse.fight_id.in_(fight_ids)).delete(synchronize_session=False)
        db.query(CastEvent).filter(CastEvent.fight_id.in_(fight_ids)).delete(synchronize_session=False)
        db.query(Death).filter(Death.fight_id.in_(fight_ids)).delete(synchronize_session=False)
        db.query(Fight).filter(Fight.report_id == report.id).delete(synchronize_session=False)
    db.delete(report)
    db.flush()


# Two members log one raid (owner, 2026-12-30: 113 pulls stood in the guild twice). The same pull, as the two
# logs hold it, is the same boss, difficulty and result, starting this close to the stored copy and as long:
# measured over five nights, starts 2.5 to 11.7 s apart and lengths at most 1.3 s apart, while two pulls of
# one boss are never that close. The log imported first keeps the pull; the other adds only what it lacks.
TWIN_START_MS = 15_000
TWIN_LENGTH_MS = 3_000


def _twin_ids(db: Session, report: Report, fights: list[dict]) -> set[int]:
    """The pulls among `fights` (Warcraft Logs' rows for `report`) that the guild already holds from another
    log of the same raid."""
    if not fights or report.report_date is None:
        return set()
    base = report.report_date.timestamp() * 1000
    stored: dict[tuple, list[tuple[float, int]]] = {}
    rows = (db.query(Fight, Report.report_date).join(Report, Report.id == Fight.report_id)
            .filter(Fight.boss_name.in_({f["name"] for f in fights})).all())
    for other, when in rows:
        if other.report_id == report.id or when is None or other.start_time_ms is None:
            continue
        stored.setdefault((other.boss_name, other.difficulty, other.is_kill), []).append(
            (when.timestamp() * 1000 + other.start_time_ms, other.duration_ms or 0))
    twins = set()
    for f in fights:
        started, length = base + f["startTime"], f["endTime"] - f["startTime"]
        for at, took in stored.get((f["name"], f.get("difficulty"), bool(f.get("kill"))), ()):
            if abs(at - started) <= TWIN_START_MS and abs(took - length) <= TWIN_LENGTH_MS:
                twins.add(f["id"])
                break
    return twins


def _store_kill_parses(wcl: WCLClient, code: str, db: Session, report_id: int, raiders: dict[str, Raider]) -> None:
    """WCL parses for every kill of the report that has none yet: new kills, and kills WCL hadn't
    ranked at the last import (it ranks a few minutes after upload). Never fails the import."""
    have = db.query(KillParse.fight_id).distinct()
    kills = {f.wcl_fight_id: f for f in db.query(Fight).filter(
        Fight.report_id == report_id, Fight.is_kill == True, ~Fight.id.in_(have))}
    if not kills:
        return
    renames = load_renames(db)
    try:
        rankings = wcl.fetch_rankings(code, sorted(kills))
    except Exception as e:
        logger.warning("Parses for report %s failed: %s", code, e)
        return
    if not isinstance(rankings, dict):   # defensive: e.g. a mocked client in tests
        return
    for wcl_fid, players in rankings.items():
        fight = kills.get(wcl_fid)
        for name, p in players.items() if fight else ():
            raider = raiders.get(current_name(name, renames))
            if raider:
                db.add(KillParse(fight_id=fight.id, raider_id=raider.id, metric=p["metric"], parse_pct=p["parse"],
                                 ilvl_parse_pct=p.get("ilvl_parse"), amount=p.get("amount"), spec=p.get("spec")))


def run_ingestion(report_url: str, db: Session, force: bool = False, update: bool = False) -> Report:
    """
    Full ingestion pipeline for a single WCL report.

    Fetches report metadata, fights, deaths (first 5 per fight), and cast events
    for tracked abilities. Raiders are resolved via an in-memory cache so we make
    at most one DB round-trip per unique player name.  All event rows are queued
    in the ORM identity map and written in a single commit.

    WCL event queries that don't depend on each other run concurrently, and raw
    responses are cached locally (unless the report changed since), so a re-ingest
    usually only re-downloads the report metadata.

    `update=True` on an imported report (a log still being written to): keeps everything
    stored and imports only the pulls added since — WCL data is fetched for those
    pulls alone. `report.new_pulls` says how many were added.

    A pull the guild already holds from another log of the same raid is left out, whatever log it is in
    (`_twin_ids`); `report.twin_pulls` says how many were.
    """
    code = _extract_code(report_url)

    existing = db.query(Report).filter(Report.wcl_code == code).first()
    if existing and not update:
        if force:
            _delete_report(code, db)
            existing = None
        else:
            raise ValueError(f"Report {code} has already been ingested.")

    cache = for_session(db)
    wcl = WCLClient(settings.wcl_client_id, settings.wcl_client_secret,
                    user_token=wcl_auth.get_user_token(), cache=cache)

    # --- 1. Fetch report metadata (always fresh — tells us whether cached events are stale) ---
    data = wcl.fetch_report(code)
    rpt = data["reportData"]["report"]
    cache.sync_report(code, rpt.get("endTime"))

    if not rpt.get("zone"):
        raise ValueError("This report has no zone information (is it a private log?).")

    zone = rpt["zone"]
    tier = _get_or_create_tier(db, zone["id"], zone["name"])

    if existing:   # update: add to the stored report
        report = existing
        report.ingested_at = datetime.utcnow()
        stored = {wcl_id for (wcl_id,) in db.query(Fight.wcl_fight_id).filter(Fight.report_id == report.id)}
    else:
        report = Report(
            wcl_code=code,
            tier_id=tier.id,
            title=rpt.get("title"),
            report_date=datetime.fromtimestamp(rpt["startTime"] / 1000),
            ingested_at=datetime.utcnow(),
        )
        db.add(report)
        db.flush()
        stored = set()

    # --- 2. Build in-memory lookup dicts ---
    actors: dict[int, dict] = {a["id"]: a for a in rpt["masterData"]["actors"]}
    ability_names: dict[int, str] = {
        a["gameID"]: a["name"] for a in rpt["masterData"]["abilities"]
    }

    # --- 3. Filter to the boss fights of the tracked difficulties (Heroic and Mythic, app/difficulty.py) ---
    # Ignored bosses (not prog bosses, owner's call) aren't imported at all, so no page or total sees them.
    tracked_fights = [
        f for f in rpt["fights"]
        if f.get("difficulty") in difficulty.TRACKED and f.get("kill") is not None
        and f.get("name") not in IGNORED_BOSSES
    ]
    if not tracked_fights:
        raise ValueError(
            "No Heroic or Mythic boss fights found in this report. "
            "Make sure the log contains Heroic or Mythic difficulty encounters."
        )

    # Pull numbers below come from every pull in the log, so new ones continue the count.
    all_tracked_fights = tracked_fights
    tracked_fights = [f for f in all_tracked_fights if f["id"] not in stored]
    twins = _twin_ids(db, report, tracked_fights)
    tracked_fights = [f for f in tracked_fights if f["id"] not in twins]
    report.new_pulls = len(tracked_fights)
    report.twin_pulls = len(twins)
    if not tracked_fights:   # update with nothing new (kills WCL has ranked since still get their parses)
        _store_kill_parses(wcl, code, db, report.id, {r.name: r for r in db.query(Raider)})
        db.commit()
        return report

    # --- 4. Sequential pull numbers per boss and difficulty within this report ---
    boss_sequence: dict[tuple, list[int]] = {}
    for fight in sorted(all_tracked_fights, key=lambda x: x["id"]):
        boss_sequence.setdefault((fight["name"], fight["difficulty"]), []).append(fight["id"])
    fight_pull_number: dict[int, int] = {}
    for boss, fids in boss_sequence.items():
        for i, fid in enumerate(fids, 1):
            fight_pull_number[fid] = i

    # --- 5. Create Fight rows in one flush ---
    fight_map: dict[int, Fight] = {}
    fight_objs = []
    for f in tracked_fights:
        fight = Fight(
            report_id=report.id,
            wcl_fight_id=f["id"],
            boss_name=f["name"],
            difficulty=f.get("difficulty"),
            is_kill=bool(f.get("kill")),
            pull_number=fight_pull_number[f["id"]],
            duration_ms=f["endTime"] - f["startTime"],
            start_time_ms=f["startTime"],
            end_time_ms=f["endTime"],
            encounter_id=f.get("encounterID"),
            fight_pct=0.0 if f.get("kill") else f.get("fightPercentage"),
            boss_pct=0.0 if f.get("kill") else f.get("bossPercentage"),
            last_phase=f.get("lastPhase"),
            phase_starts=_json.dumps([[p["id"], p["startTime"]] for p in f.get("phaseTransitions") or []]),
            wipe_called_ms=f.get("wipeCalledTime"),
        )
        fight_objs.append(fight)
        db.add(fight)
    db.flush()

    # Phase names per encounter (shared across reports) — insert any we haven't seen.
    known = {(p.encounter_id, p.phase_id) for p in db.query(EncounterPhase).all()}
    for enc in rpt.get("phases") or []:
        for p in enc.get("phases") or []:
            if (enc["encounterID"], p["id"]) not in known:
                known.add((enc["encounterID"], p["id"]))
                db.add(EncounterPhase(encounter_id=enc["encounterID"], phase_id=p["id"], name=p["name"],
                                      is_intermission=bool(p.get("isIntermission"))))
    for fight in fight_objs:
        fight_map[fight.wcl_fight_id] = fight

    fight_ids = list(fight_map.keys())

    # --- 5b. Fetch all independent WCL event data concurrently ---
    # Defensive CDs → WCL Casts dataType; HP pots → WCL Healing dataType; procs → Buffs.
    # The cast-ability heals feed the self-heal enrichment in step 8.
    tracked = db.query(TrackedAbility).all()
    cast_ids = [t.ability_id for t in tracked if t.wcl_data_type == "cast"]
    heal_ids = [t.ability_id for t in tracked if t.wcl_data_type == "heal"]
    buff_ids = [t.ability_id for t in tracked if t.wcl_data_type == "buff"]
    with ThreadPoolExecutor(max_workers=5) as pool:
        deaths_job = pool.submit(wcl.fetch_all_deaths, code, fight_ids)
        overkill_job = pool.submit(wcl.fetch_overkill_hits, code, fight_ids)
        roles_job = pool.submit(wcl.fetch_player_roles, code, fight_ids)
        sor_job = pool.submit(wcl.fetch_buff_applications, code, fight_ids, [SPIRIT_OF_REDEMPTION_BUFF_ID])
        utility_job = pool.submit(wcl.fetch_utility, code, fight_ids)
        casts_job = pool.submit(wcl.fetch_all_casts, code, fight_ids, cast_ids) if cast_ids else None
        # One Healing query for both (pots, and defensives that also heal); split by ability below.
        all_heals_job = pool.submit(wcl.fetch_all_heals, code, fight_ids, heal_ids + cast_ids) if heal_ids or cast_ids else None
        buffs_job = pool.submit(wcl.fetch_all_buffs, code, fight_ids, buff_ids) if buff_ids else None
        # Boss mechanics (app/mechanics.py) — only for bosses in this report that have any.
        mechanic_jobs = []   # (kind, future)
        collision_jobs = []  # (mechanic, trigger ids, future)
        carrier_jobs = []    # (mechanic, damage future, carrier debuff future)
        soak_jobs = []       # futures of the bosses' soak casts
        for boss, mechanics in BOSS_MECHANICS.items():
            boss_fight_ids = [fid for fid, f in fight_map.items() if f.boss_name == boss]
            if not boss_fight_ids:
                continue
            for kind, fetch in (("damage", wcl.fetch_damage_taken_by_ability), ("debuff", wcl.fetch_debuff_applications)):
                ids = sorted({aid for m in mechanics for k, aid in m.sources if k == kind})
                if ids:
                    mechanic_jobs.append((kind, pool.submit(fetch, code, boss_fight_ids, ids)))
            soak_casts = sorted({m.soak[0] for m in mechanics if m.soak})
            if soak_casts:
                soak_jobs.append(pool.submit(wcl.fetch_enemy_casts, code, boss_fight_ids, soak_casts))
            for m in mechanics:
                # the pulls this mechanic counts on (all, unless its definition names difficulties)
                its_fights = [fid for fid in boss_fight_ids if tracked_on(m, fight_map[fid].difficulty)]
                if not its_fights:
                    continue
                trigger_ids = [aid for k, aid in m.sources if k == "collision"]
                if trigger_ids:
                    collision_jobs.append((m, set(trigger_ids), pool.submit(
                        wcl.fetch_debuff_applications, code, its_fights, trigger_ids)))
                hit_ids = [aid for k, aid in m.sources if k == "carrier-hit"]
                if hit_ids and m.carrier_debuff:
                    carrier_jobs.append((m, pool.submit(wcl.fetch_damage_taken_by_ability, code, its_fights, hit_ids),
                                         pool.submit(wcl.fetch_debuff_events, code, its_fights, [m.carrier_debuff])))
        # Wipe triggers (app/mechanics.py): when/where the NPC was first hit per pull, plus what its cause needs.
        trigger_jobs = []    # (trigger, boss fight ids, first-hit future, {input: future})
        for boss, triggers in WIPE_TRIGGERS.items():
            for t in triggers:
                # its pulls: this boss's fights of the difficulties the trigger counts on
                boss_fight_ids = [fid for fid, f in fight_map.items()
                                  if f.boss_name == boss and tracked_on(t, f.difficulty)]
                npc_actors = [aid for aid, a in actors.items() if a.get("gameID") == t.npc_game_id]
                if not boss_fight_ids or not npc_actors:
                    continue   # no such pulls, or the NPC never appeared in this log
                if t.burst_debuff:   # a burst trigger (orb_bursts): the raid's debuff waves and the casts that explain them
                    ids = list(dict.fromkeys(i for i in (t.burst_debuff, *t.swap, t.pop_debuff) if i))
                    trigger_jobs.append((t, boss_fight_ids, npc_actors, None, {
                        "debuffs": pool.submit(wcl.fetch_debuff_events, code, boss_fight_ids, ids),
                        "casts": pool.submit(wcl.fetch_enemy_casts, code, boss_fight_ids, list(t.skip_casts))}))
                    continue
                inputs = {
                    "carrier_events": t.carrier_debuff and pool.submit(wcl.fetch_debuff_events, code, boss_fight_ids, [t.carrier_debuff]),
                    "blame_hits": t.blame_ability and pool.submit(wcl.fetch_damage_taken_by_ability, code, boss_fight_ids, [t.blame_ability]),
                    "positions": t.position_ability and pool.submit(wcl.fetch_positions, code, boss_fight_ids, t.position_ability),
                    "soak_casts": t.soak_cast and pool.submit(wcl.fetch_enemy_casts, code, boss_fight_ids, [t.soak_cast]),
                    "add_casts": t.add_cast_ids and pool.submit(wcl.fetch_enemy_casts, code, boss_fight_ids, list(t.add_cast_ids)),
                    "break_events": t.break_debuff and pool.submit(wcl.fetch_debuff_applications, code, boss_fight_ids, [t.break_debuff]),
                }
                first = (pool.submit(wcl.fetch_enemy_casts, code, boss_fight_ids, [t.cast_id]) if t.cast_id
                         else pool.submit(wcl.fetch_first_hits, code, boss_fight_ids, npc_actors))
                trigger_jobs.append((t, boss_fight_ids, npc_actors, first, {k: job for k, job in inputs.items() if job}))

    # --- 6. Raider cache — load existing raiders once, create new ones in batch ---
    existing_raiders = db.query(Raider).all()
    raider_cache: dict[str, Raider] = {r.name: r for r in existing_raiders}
    renames = load_renames(db)

    def get_or_cache_raider(name: str, subtype: Optional[str], icon: Optional[str] = None) -> Optional[Raider]:
        if not name or name == "Unknown":
            return None
        name = current_name(name, renames)
        spec, role = _parse_role_from_icon(icon)
        if name in raider_cache:
            r = raider_cache[name]
            if subtype and not r.class_name:
                r.class_name = _wcl_class_to_display(subtype)
            if spec and not r.spec_name:
                r.spec_name = spec
            if role and not r.role:
                r.role = role
            return r
        r = Raider(
            name=name,
            class_name=_wcl_class_to_display(subtype) if subtype else None,
            spec_name=spec,
            role=role,
        )
        db.add(r)
        db.flush()
        db.add(RaiderStatus(raider_id=r.id, status="yellow", updated_at=datetime.utcnow()))
        db.flush()
        raider_cache[name] = r
        return r

    # --- 7. Deaths (first MAX_DEATH_LIMIT per fight) ---
    # Who died and when: WCL's death events. Killing ability: the death event's own
    # field if present, else the player's nearest overkill hit (within 1.5 s), else
    # filled in from the last hits further down.
    overkill_by_target: dict[tuple, list[tuple]] = {}
    for ev in overkill_job.result():
        if ev.get("abilityGameID"):
            overkill_by_target.setdefault((ev.get("fight"), ev.get("targetID")), []).append(
                (ev["timestamp"], ev["abilityGameID"]))
    _KILLING_HIT_WINDOW_MS = 1_500

    def _killing_ability(ev: dict) -> Optional[int]:
        aid = ev.get("killingAbilityGameID") or ev.get("abilityGameID")
        if aid:
            return aid
        hits = overkill_by_target.get((ev.get("fight"), ev.get("targetID")), [])
        near = [(abs(ts - ev["timestamp"]), a) for ts, a in hits if abs(ts - ev["timestamp"]) <= _KILLING_HIT_WINDOW_MS]
        return min(near)[1] if near else None

    # Spirit of Redemption (Holy Priest): lethal damage turns the priest into an angel
    # instead of dying, and WCL logs no death (or only one when the angel ends).
    # Count it as a death at the moment it procs, replacing any death logged while
    # the angel was up. It doesn't count toward the deaths that lose the pull (owner, 2026-10-26):
    # stored with death_order 0 and left out of the cutoffs.
    sor_procs = sor_job.result()
    if not isinstance(sor_procs, list):   # defensive: e.g. a mocked client in tests
        sor_procs = []
    _ANGEL_MS = 20_000
    death_events = list(deaths_job.result())
    for proc in sor_procs:
        death_events = [d for d in death_events
                        if not (d.get("fight") == proc.get("fight") and d.get("targetID") == proc.get("targetID")
                                and 0 <= d["timestamp"] - proc["timestamp"] <= _ANGEL_MS)]
        death_events.append({"fight": proc.get("fight"), "targetID": proc.get("targetID"),
                             "timestamp": proc["timestamp"], "type": "death", "sor": True})

    deaths_per_fight: dict[int, list[dict]] = {}
    for ev in death_events:
        fid = ev.get("fight")
        if fid not in fight_map:
            continue
        actor = actors.get(ev.get("targetID"), {})
        if actor.get("type") != "Player":
            continue
        deaths_per_fight.setdefault(fid, []).append({**ev, "abilityGameID": _killing_ability(ev)})

    # Detect raid-wide wipe mechanics: 5+ player deaths to the SAME ability within a
    # 1.5-second window. Clustering is scoped per-ability so that an individual
    # mistake (e.g. failing a personal debuff) isn't swept in just because it
    # happens shortly before/after an unrelated mass-death mechanic finishes the
    # raid off — those deaths only cluster with others killed by that same ability.
    _WIPE_WIPE_MIN_DEATHS = 5
    _WIPE_WIPE_WINDOW_MS  = 1_500

    def _wipe_wipe_keys(events: list[dict]) -> set[tuple]:
        """Returns (ability_id, timestamp) keys for events inside a wipe-wipe cluster."""
        by_ability: dict[int, list[int]] = {}
        for ev in events:
            aid = ev.get("abilityGameID") or 0
            by_ability.setdefault(aid, []).append(ev["timestamp"])
        clustered: set[tuple] = set()
        for aid, ts_list in by_ability.items():
            ts = sorted(ts_list)
            for i in range(len(ts) - _WIPE_WIPE_MIN_DEATHS + 1):
                if ts[i + _WIPE_WIPE_MIN_DEATHS - 1] - ts[i] <= _WIPE_WIPE_WINDOW_MS:
                    for j in range(i, len(ts)):
                        if ts[j] - ts[i] <= _WIPE_WIPE_WINDOW_MS:
                            clustered.add((aid, ts[j]))
                        else:
                            break
        return clustered

    wipe_wipe_keys_per_fight: dict[int, set[tuple]] = {}
    for fid, evs in deaths_per_fight.items():
        clustered = _wipe_wipe_keys(evs)
        if clustered:
            fight_map[fid].is_wipe_wipe = True
            wipe_wipe_keys_per_fight[fid] = clustered

    # Death events per fight (Spirit of Redemption left out), for the defensives cutoff: casts after the
    # MAX_DEATH_LIMIT-th are discarded, the rest keep how many came before them (cut at query time).
    death_ts_per_fight: dict[int, list[int]] = {
        fid: sorted(ev["timestamp"] for ev in evs if not ev.get("sor")) for fid, evs in deaths_per_fight.items()}

    death_rows = []
    death_meta: list[tuple] = []  # (Death row, wcl_fight_id, actor_id, death_ts)

    for fid, evs in deaths_per_fight.items():
        clustered_keys = wipe_wipe_keys_per_fight.get(fid, set())
        # Every death counts, a battle-rezzed player dying again too (owner, 2026-10-30).
        order = 0
        for ev in sorted(evs, key=lambda e: e["timestamp"]):
            if order >= MAX_DEATH_LIMIT:
                break
            actor = actors.get(ev.get("targetID"), {})
            raider = get_or_cache_raider(actor.get("name", "Unknown"), actor.get("subType"), actor.get("icon"))
            if not raider:
                continue
            if not ev.get("sor"):
                order += 1
            raw_id = ev.get("abilityGameID")
            ability_id = raw_id if raw_id else None   # treat 0 / None as unknown
            ability_name = ability_names.get(ability_id) if ability_id else None
            row = Death(
                fight_id=fight_map[fid].id,
                raider_id=raider.id,
                report_code=code,
                death_order=0 if ev.get("sor") else order,
                counts_from=order + 1 if ev.get("sor") else order,
                time_ms=ev["timestamp"],
                ability_name=ability_name,
                ability_id=ability_id,
                is_wipe_wipe=(ev.get("abilityGameID") or 0, ev["timestamp"]) in clustered_keys,
            )
            death_rows.append(row)
            death_meta.append((row, fid, ev.get("targetID"), ev["timestamp"]))

    db.add_all(death_rows)

    # --- 7b. Fetch last 3 damage events before each death ---
    # Scoped to the specific raiders who died (see fetch_damage_taken_for_fights
    # docstring for why fetching every player's damage silently truncates on
    # heavy-damage fights).
    target_names_by_fight: dict[int, list[str]] = {}
    for _, fid, actor_id, _ in death_meta:
        name = actors.get(actor_id, {}).get("name")
        if name and name not in target_names_by_fight.get(fid, []):
            target_names_by_fight.setdefault(fid, []).append(name)
    if target_names_by_fight:
        all_damage = wcl.fetch_damage_taken_for_fights(code, target_names_by_fight)

        # Group by (wcl_fight_id, actor_id), sorted by timestamp
        damage_by_fa: dict[tuple, list] = {}
        for ev in all_damage:
            key = (ev.get("fight"), ev.get("targetID"))
            if key[0] and key[1]:
                damage_by_fa.setdefault(key, []).append(ev)
        for lst in damage_by_fa.values():
            lst.sort(key=lambda e: e["timestamp"])

        for death_row, wcl_fid, actor_id, death_ts in death_meta:
            if not actor_id or not wcl_fid:
                continue
            prior = [
                e for e in damage_by_fa.get((wcl_fid, actor_id), [])
                if e["timestamp"] <= death_ts and e.get("amount", 0) > 0
            ]
            last3 = prior[-3:]
            if last3:
                hits = []
                for e in last3:
                    ab_id = e.get("abilityGameID") or None
                    hits.append({
                        "name": ability_names.get(ab_id, "Unknown") if ab_id else "Unknown",
                        "id": ab_id,
                    })
                death_row.last_hits = _json.dumps(hits)
                # No overkill hit to name the killer (e.g. the blow was partly absorbed):
                # the last damage taken before death is the killing blow.
                if death_row.ability_id is None and hits[-1]["id"]:
                    death_row.ability_id = hits[-1]["id"]
                    death_row.ability_name = hits[-1]["name"]

    # Raid-wipe mechanics (an enrage — nobody's mistake): left out of death counts like wipe-wipes.
    for death_row in death_rows:
        if death_row.ability_id in WIPE_ABILITY_IDS:
            death_row.is_wipe_wipe = True

    # --- 7c. Wipe triggers: a pull lost before its limit-th death (e.g. a viper on Ula'tek, owner's rule
    # 2026-10-24). Stored for every pull with lost_from_deaths (the smallest wipe limit it loses the pull
    # at); nothing after it counts at those limits: deaths, defensives and mechanics, all at query time.
    wipe_blames = []

    def store_losses(t, losses, first_hits):
        nonlocal wipe_blames
        for fid, lost in losses.items():
            fight = fight_map[fid]
            if lost and t.cast_id:
                lost = PullLoss(lost.lost_at, "cast")
            if not lost:
                continue
            # Stored only if the NPC's first hit came before the MAX_DEATH_LIMIT-th death: an egg broken by a
            # mass wipe spawns its viper after everyone died. It loses the pull at limits whose last death came
            # after the cut (the egg's end, else the first hit or cast), not the first hit (owner, 2026-10-30):
            # a carrier killed by their own hatch never beats their viper, and a higher limit never counts fewer deaths.
            died_by = lambda ms: sum(1 for r in death_rows if r.fight_id == fight.id and r.death_order > 0 and r.time_ms <= ms)
            if died_by(first_hits[fid][0]) >= MAX_DEATH_LIMIT:
                continue
            lost_from = 1 + died_by(lost.lost_at)
            if fight.lost_at_ms is not None:   # another trigger lost it too: the earlier one counts
                if fight.lost_at_ms <= lost.lost_at:
                    continue
                wipe_blames = [b for b in wipe_blames if b.fight_id != fight.id]
            fight.lost_at_ms, fight.lost_to, fight.lost_cause = lost.lost_at, t.key, lost.cause
            fight.lost_from_deaths = lost_from
            for actor_id in lost.blamed:
                actor = actors.get(actor_id, {})
                raider = get_or_cache_raider(actor.get("name", "Unknown"), actor.get("subType"), actor.get("icon"))
                if raider:
                    wipe_blames.append(WipeBlame(fight_id=fight.id, raider_id=raider.id))

    for t, boss_fight_ids, npc_actors, first_job, input_jobs in trigger_jobs:
        if t.burst_debuff:   # The Coiled Altar's orbs: the first unexplained burst loses the pull (orb_pull_lost)
            inputs = {k: _by_fight(r if isinstance(r := job.result(), list) else []) for k, job in input_jobs.items()}
            losses, first_hits = {}, {}
            for fid in boss_fight_ids:
                if fight_map[fid].is_kill:
                    continue
                debuffs, casts = inputs["debuffs"].get(fid, []), inputs["casts"].get(fid, [])
                bursts = orb_bursts(t, debuffs, casts, _json.loads(fight_map[fid].phase_starts or "[]"))
                if bursts:
                    first_hits[fid] = (bursts[0], None)
            # Pulls a burst lost: where the orbs lay and the players stood (orb_near), fetched for these only.
            lost_fids = list(first_hits)
            if lost_fids and t.orb_spawns:
                ids = [c for c, _ in t.orb_spawns] + list(t.skip_casts) + ([t.deluge_cast] if t.deluge_cast else [])
                at_casts = _by_fight(r if isinstance(r := wcl.fetch_enemy_casts_at(code, lost_fids, ids), list) else [])
                pos_events = wcl.fetch_positions(code, lost_fids, list(t.position_abilities))
                positions: dict = {}
                for e in pos_events if isinstance(pos_events, list) else []:
                    if "x" in e:
                        positions.setdefault(e["fight"], {}).setdefault(e.get("targetID"), []).append(
                            (e["timestamp"], e["x"] / 100, e["y"] / 100))
                # Every player's position just before the burst (the carry abilities alone are too sparse), and the
                # orbs' pulses over the whole pull (which orbs are still on the ground: orb_ground).
                near_pos = wcl.fetch_window_positions(code, {fid: (first_hits[fid][0] - ORB_POSITIONS_BEFORE_MS,
                                                                   first_hits[fid][0] + 200) for fid in lost_fids})
                players = {aid for aid, a in actors.items() if a.get("type") == "Player"}
                for e in near_pos if isinstance(near_pos, list) else []:
                    if e.get("actor") in players:
                        positions.setdefault(e["fight"], {}).setdefault(e["actor"], []).append(
                            (e["timestamp"], e["x"] / 100, e["y"] / 100))
                for by_actor in positions.values():
                    for samples in by_actor.values():
                        samples.sort()
                ticks: dict = {}
                if t.tick_ability:
                    tick_events = wcl.fetch_tick_times(code, {fid: (fight_map[fid].start_time_ms or 0, first_hits[fid][0] + 1000)
                                                              for fid in lost_fids}, t.tick_ability)
                    for e in tick_events if isinstance(tick_events, list) else []:
                        ticks.setdefault(e["fight"], []).append(e["timestamp"])
            else:
                at_casts, positions, ticks = {}, {}, {}
            for fid in lost_fids:
                phases = _json.loads(fight_map[fid].phase_starts or "[]")
                losses[fid] = orb_pull_lost(t, first_hits[fid][0], inputs["debuffs"].get(fid, []),
                                            at_casts.get(fid) or inputs["casts"].get(fid, []),
                                            positions.get(fid), phases, blast_yd(report.report_date), ticks.get(fid))
            store_losses(t, losses, first_hits)
            continue
        first_hits = first_job.result()
        if t.cast_id and isinstance(first_hits, list):   # a cast trigger: its moment, as a "first hit" with no position
            casts = _by_fight(first_hits)
            first_hits = {fid: (at, None) for fid in boss_fight_ids
                          if (at := cast_trigger_at(t, casts.get(fid, []), set(npc_actors))) is not None}
        if not isinstance(first_hits, dict):   # defensive: e.g. a mocked client in tests
            continue
        inputs = {k: _by_fight(job.result()) for k, job in input_jobs.items()}

        def judge(fid, hit, add_positions=()):
            got = lambda k: inputs.get(k, {}).get(fid, [])
            return pull_lost(t, hit, _json.loads(fight_map[fid].phase_starts or "[]"),
                             got("carrier_events"), got("blame_hits"), got("positions"),
                             [e["timestamp"] for e in got("soak_casts")], [e["timestamp"] for e in got("add_casts")],
                             got("break_events"), add_positions)
        losses = {fid: judge(fid, first_hits.get(fid)) for fid in boss_fight_ids if not fight_map[fid].is_kill}
        # NPCs that appeared together (first hit within NPCS_TOGETHER_MS of the first): each judged on its own,
        # every proven cause blamed (owner, 2026-10-27). Fetched only for pulls it lost (~1 WCL point each).
        hits = {fid: [first_hits[fid]] for fid, lost in losses.items() if lost}
        together = [fid for fid in hits if first_hits[fid][1] and not t.cast_id]
        if together:
            npc_hits = wcl.fetch_enemy_positions(code, {fid: (first_hits[fid][0], first_hits[fid][0] + NPCS_TOGETHER_MS)
                                                        for fid in together}, npc_actors)
            earliest: dict[tuple, dict] = {}
            for e in npc_hits if isinstance(npc_hits, list) else []:
                k = (e.get("fight"), e.get("targetID"), e.get("targetInstance"))
                if "x" in e and (k not in earliest or e["timestamp"] < earliest[k]["timestamp"]):
                    earliest[k] = e
            for (fid, _, _), e in sorted(earliest.items(), key=lambda kv: kv[1]["timestamp"]):
                hit = (e["timestamp"], (e["x"] / 100, e["y"] / 100))
                if fid in hits and hit != first_hits[fid]:
                    hits[fid].append(hit)
        judged = {fid: [judge(fid, h) for h in hs] for fid, hs in hits.items()}
        # Still no cause, NPC position known: where the adds stood before it appeared (fetched only for these
        # pulls, ADD_POSITIONS_BEFORE_MS before it — ~1 WCL point each).
        unknown = [fid for fid, ls in judged.items()
                   if any(l and l.cause is None and h[1] for l, h in zip(ls, hits[fid]))]
        add_actors = [aid for aid, a in actors.items() if a.get("gameID") in t.add_npc_ids]
        if add_actors and unknown:
            windows = {fid: (hits[fid][0][0] - ADD_POSITIONS_BEFORE_MS, hits[fid][-1][0] + 1_000) for fid in unknown}
            add_positions = _by_fight(wcl.fetch_enemy_positions(code, windows, add_actors))
            for fid in unknown:
                judged[fid] = [judge(fid, h, add_positions.get(fid, [])) for h in hits[fid]]
        losses.update({fid: merge_losses(ls) for fid, ls in judged.items()})
        store_losses(t, losses, first_hits)
    db.add_all(wipe_blames)

    # Role/spec each player played in each pull (used by spec filters below and step 9).
    roles_by_fight = roles_job.result()
    if not isinstance(roles_by_fight, dict):   # defensive: e.g. a mocked client in tests
        roles_by_fight = {}

    # --- 8. Cast/heal events for tracked abilities (fetched in step 5b) ---
    if tracked:
        category_map: dict[int, str] = {t.ability_id: t.category for t in tracked}
        spec_filter_map: dict[int, Optional[str]] = {t.ability_id: t.spec_filter for t in tracked}
        event_rows = []
        cast_meta: list[tuple] = []  # (row, wcl_fight_id, source_actor_id, ability_id, time_ms)

        def _make_cast_row(ev: dict, heal_amount=None) -> Optional[CastEvent]:
            fid = ev.get("fight")
            if fid not in fight_map:
                return None
            # Discard anything after the MAX_DEATH_LIMIT-th death event; the rest is cut at query time
            deaths_before = bisect_left(death_ts_per_fight.get(fid, []), ev["timestamp"])
            if deaths_before >= MAX_DEATH_LIMIT:
                return None
            actor = actors.get(ev.get("sourceID"), {})
            if actor.get("type") != "Player":
                return None
            raider = get_or_cache_raider(actor.get("name", "Unknown"), actor.get("subType"), actor.get("icon"))
            if not raider:
                return None
            ability_id = ev.get("abilityGameID")
            required_spec = spec_filter_map.get(ability_id)
            # The spec they played in this pull (players swap — a Balance druid can tank as Guardian).
            spec = roles_by_fight.get(fid, {}).get(ev.get("sourceID"), (None, None))[1] or raider.spec_name
            if required_spec and spec not in [s.strip() for s in required_spec.split(",")]:
                return None
            return CastEvent(
                fight_id=fight_map[fid].id,
                raider_id=raider.id,
                report_code=code,
                event_type=category_map.get(ability_id, "defensive_cd"),
                ability_name=ability_names.get(ability_id),
                ability_id=ability_id,
                time_ms=ev["timestamp"],
                heal_amount=heal_amount,
                deaths_before=deaths_before,
            )

        if cast_ids:
            for ev in casts_job.result():
                row = _make_cast_row(ev)
                if row:
                    event_rows.append(row)
                    cast_meta.append((row, ev.get("fight"), ev.get("sourceID"), ev.get("abilityGameID"), ev["timestamp"]))

        all_heals = all_heals_job.result() if all_heals_job else []
        if not isinstance(all_heals, list):   # defensive: e.g. a mocked client in tests
            all_heals = []
        heal_id_set, cast_id_set = set(heal_ids), set(cast_ids)

        if heal_ids:
            for ev in (e for e in all_heals if e.get("abilityGameID") in heal_id_set):
                # Real healing only. WCL's Healing dataType mixes in `type: 'absorbed'`
                # events (shield damage-absorption logs, e.g. from an active absorb
                # buff) alongside genuine `type: 'heal'` events — only the latter is
                # actual healing. A pot/healthstone that gets fully converted into a
                # shield (amount=0 on its own heal event) is left blank, not counted.
                if ev.get("type") != "heal":
                    continue
                heal_amount = ev.get("amount") or 0
                row = _make_cast_row(ev, heal_amount=heal_amount)
                if row:
                    event_rows.append(row)

        # Some defensive CDs are also direct self-heals (e.g. Exhilaration, Enraged
        # Regeneration) — enrich those cast rows with the heal amount from the same
        # ability/actor/fight, matched to the nearest heal event within a small window.
        # Pure-absorb defensives (Ice Barrier, Anti-Magic Shell, ...) only ever produce
        # `type: 'absorbed'` shield-consumption events here, never `type: 'heal'`, so
        # they never pick up a heal_amount — only genuine healing does.
        if cast_meta:
            heal_events = [e for e in all_heals if e.get("abilityGameID") in cast_id_set]
            heal_by_key: dict[tuple, list[tuple]] = {}
            for ev in heal_events:
                if ev.get("type") != "heal":
                    continue
                key = (ev.get("fight"), ev.get("sourceID"), ev.get("abilityGameID"))
                amt = ev.get("amount") or 0
                heal_by_key.setdefault(key, []).append((ev["timestamp"], amt))
            for lst in heal_by_key.values():
                lst.sort()

            _HEAL_MATCH_WINDOW_MS = 2_000
            for row, fid, source_id, ability_id, cast_ts in cast_meta:
                candidates = heal_by_key.get((fid, source_id, ability_id))
                if not candidates:
                    continue
                nearest_ts, nearest_amt = min(candidates, key=lambda c: abs(c[0] - cast_ts))
                if abs(nearest_ts - cast_ts) <= _HEAL_MATCH_WINDOW_MS:
                    row.heal_amount = nearest_amt

        if buff_ids:
            for ev in buffs_job.result():
                row = _make_cast_row(ev)
                if row:
                    event_rows.append(row)

        db.add_all(event_rows)

    # --- 9. Participants per pull, with the role/spec they played in that pull ---
    for f in tracked_fights:
        seen: set[int] = set()
        roles = roles_by_fight.get(f["id"], {})
        for actor_id in (f.get("friendlyPlayers") or []) + [a for a in roles if a not in (f.get("friendlyPlayers") or [])]:
            actor = actors.get(actor_id, {})
            if actor.get("type") != "Player":
                continue
            raider = get_or_cache_raider(actor.get("name", "Unknown"), actor.get("subType"), actor.get("icon"))
            if raider and raider.id not in seen:
                seen.add(raider.id)
                role, spec = roles.get(actor_id, (None, None))
                db.add(FightPlayer(fight_id=fight_map[f["id"]].id, raider_id=raider.id, role=role, spec=spec))

    # --- 9b. Parses on kills (WCL rankings: DPS, healers HPS, no tanks) ---
    db.flush()
    _store_kill_parses(wcl, code, db, report.id, raider_cache)

    # --- 10. Boss mechanic events (all of them; hits are counted at query time) ---
    mechanic_rows = []
    for kind, job in mechanic_jobs:
        for ev in job.result():
            fight = fight_map.get(ev.get("fight"))
            if not fight:
                continue
            mechanic = mechanic_for(fight.boss_name, kind, ev.get("abilityGameID"), fight.difficulty)
            actor = actors.get(ev.get("targetID"), {})
            if not mechanic or actor.get("type") != "Player":
                continue
            if mechanic.ticks_only and not ev.get("tick"):
                continue
            if mechanic.skip_ticks and ev.get("tick"):
                continue
            raider = get_or_cache_raider(actor.get("name", "Unknown"), actor.get("subType"), actor.get("icon"))
            if not raider:
                continue
            mechanic_rows.append(MechanicEvent(
                fight_id=fight.id,
                raider_id=raider.id,
                mechanic=mechanic.key,
                ability_id=ev["abilityGameID"],
                time_ms=ev["timestamp"],
                amount=ev.get("amount") if kind == "damage" else None,
            ))
    # --- 11. Interrupts and dispels (all of them; the 2nd-death rule is applied at query time) ---
    utility = utility_job.result() if utility_job else None
    if isinstance(utility, list):   # defensive: e.g. a mocked client in tests
        for ev in utility:
            fight = fight_map.get(ev.get("fight"))
            actor = actors.get(ev.get("sourceID"), {})
            if not fight or actor.get("type") != "Player" or ev.get("type") not in ("interrupt", "dispel"):
                continue
            raider = get_or_cache_raider(actor.get("name", "Unknown"), actor.get("subType"), actor.get("icon"))
            if raider:
                db.add(UtilityEvent(fight_id=fight.id, raider_id=raider.id, kind=ev["type"],
                                    ability_id=ev.get("abilityGameID"), target_ability_id=ev.get("extraAbilityGameID"),
                                    target_name=ability_names.get(ev.get("extraAbilityGameID")),
                                    time_ms=ev["timestamp"]))

    # Collisions: one row per involved player, naming who they collided with.
    for mechanic, trigger_ids, job in collision_jobs:
        events = job.result()
        if not isinstance(events, list):   # defensive: e.g. a mocked client in tests
            continue
        by_fight: dict[int, list[dict]] = {}
        for ev in events:
            by_fight.setdefault(ev.get("fight"), []).append(ev)
        for wcl_fid, evs in by_fight.items():
            fight = fight_map.get(wcl_fid)
            if not fight or not tracked_on(mechanic, fight.difficulty):
                continue
            for t, involved in collisions(evs, trigger_ids):
                players = {aid: actors[aid] for aid in involved if actors.get(aid, {}).get("type") == "Player"}
                for aid, actor in players.items():
                    raider = get_or_cache_raider(actor.get("name", "Unknown"), actor.get("subType"), actor.get("icon"))
                    if not raider:
                        continue
                    others = sorted(a["name"] for other, a in players.items() if other != aid)
                    mechanic_rows.append(MechanicEvent(
                        fight_id=fight.id, raider_id=raider.id, mechanic=mechanic.key,
                        ability_id=next(iter(trigger_ids)), time_ms=t,
                        detail="collided with " + ", ".join(others),
                    ))

    # Carrier hits: damage that landed while the player carried the mechanic's debuff.
    for mechanic, damage_job, debuff_job in carrier_jobs:
        damage, debuffs = damage_job.result(), debuff_job.result()
        if not isinstance(damage, list) or not isinstance(debuffs, list):   # e.g. mocked client
            continue
        debuffs_by_fight: dict[int, list[dict]] = {}
        for ev in debuffs:
            debuffs_by_fight.setdefault(ev.get("fight"), []).append(ev)
        damage_by_fight: dict[int, list[dict]] = {}
        for ev in damage:
            damage_by_fight.setdefault(ev.get("fight"), []).append(ev)
        for wcl_fid, evs in damage_by_fight.items():
            fight = fight_map.get(wcl_fid)
            if not fight or not tracked_on(mechanic, fight.difficulty):
                continue
            for ev in carrier_hits(evs, debuffs_by_fight.get(wcl_fid, []), mechanic.carrier_debuff):
                actor = actors.get(ev.get("targetID"), {})
                if actor.get("type") != "Player":
                    continue
                raider = get_or_cache_raider(actor.get("name", "Unknown"), actor.get("subType"), actor.get("icon"))
                if raider:
                    mechanic_rows.append(MechanicEvent(
                        fight_id=fight.id, raider_id=raider.id, mechanic=mechanic.key,
                        # No amount: that damage already counts under the ability's own mechanic.
                        ability_id=ev["abilityGameID"], time_ms=ev["timestamp"],
                        detail="hit by " + (ability_names.get(ev["abilityGameID"]) or "damage"),
                    ))
    db.add_all(mechanic_rows)

    # Soak casts (e.g. Ula'tek's slam): when they landed, per pull (see Mechanic.soak).
    for job in soak_jobs:
        casts = job.result()
        if not isinstance(casts, list):   # defensive: e.g. a mocked client in tests
            continue
        soak_times: dict[int, list[int]] = {}
        for ev in casts:
            if ev.get("fight") in fight_map:
                soak_times.setdefault(ev["fight"], []).append(ev["timestamp"])
        for wcl_fid, ts in soak_times.items():
            fight_map[wcl_fid].soak_times = _json.dumps(sorted(ts))

    db.commit()
    return report


def ingest_report(report_url: str, db: Session, force: bool = False, update: bool = False) -> Report:
    """Ingest a report (or, with update, only its new pulls), and let the pages follow the newest log: a log
    newer than every other the guild holds makes its raid the one the pages show (owner, 2027-01-01). So a new
    season's first log switches the pages by itself, and so does the night's log when the pages were left on a
    raid before; the raids before stay on the Tiers page, to be picked there. A re-import, an older log, or a
    raid of the past imported for its history never moves the pages."""
    report = run_ingestion(report_url, db, force=force, update=update)
    sync_manual_blames(db, report.wcl_code)   # blames added by hand survive a re-import
    newest_other = (db.query(Report.report_date).filter(Report.id != report.id, Report.report_date.isnot(None))
                    .order_by(Report.report_date.desc()).first())
    if report.report_date is not None and (newest_other is None or report.report_date >= newest_other[0]):
        db.query(Tier).update({"is_current": False})
        db.query(Tier).filter(Tier.id == report.tier_id).update({"is_current": True})
    db.commit()
    return report
