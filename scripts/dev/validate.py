"""Raid Review data check: what the app stored and counts vs Warcraft Logs' raw data, and the agreed rules
(docs/data-rules.md) checked on every pull. Read-only: never writes the database.

    .venv\\Scripts\\python.exe scripts\\dev\\validate.py [--guild <id>] [--boss "Ula'tek"] [--night 2026-10-25] [--limit 3] [--no-wcl] [-v]

Every tracked guild by default (one block each, app/guild_cli.py); exits 1 if any guild has a FAIL.

What's stored (deaths, defensives, wipe triggers) is checked for every wipe limit; what's counted (cutoffs,
mechanics, pages) at --limit, the "Wipe at" filter (default: the agreed 2 deaths).

Sections: pulls (WCL vs stored), deaths (WCL Deaths + Spirit of Redemption vs stored, wipe-wipe flags),
wipes (is each pull lost at the right moment: wipe triggers recomputed from raw events), mechanics (stored
events vs a recount of WCL's raw events, the counting rules on what's counted, Ula'tek's eggs per night),
outliers (nights far from the boss's usual rate, incl. nights with none: data missing?) and pages
(Mechanics page vs each raider's Mechanics tab, only if the app is running).

OK = checked, nothing wrong. FAIL = the app stores or counts something WCL or the rules don't agree with.
LOOK = not wrong by any rule, worth a human look. WCL data comes from the raw-response cache the import
filled, so a run costs ~1 point per log (a log's metadata is never cached).
"""
import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import httpx

from app.guild_cli import per_guild
GUILD = per_guild(__file__)

from scripts.dev.wcltool import client, points
from app import guilds
from app.services.raider_names import current_name, load_renames
from app.database import SessionLocal
from app.death_limit import DEFAULT_DEATH_LIMIT, MAX_DEATH_LIMIT, counted_casts, counted_deaths
from app.mechanics import (BOSS_MECHANICS, HIT_MERGE_MS, IGNORED_BOSSES, LATE_HIT_MS, SOAK_AFTER_MS, SOAK_BEFORE_MS, WIPE_TRIGGERS, orb_bursts,
                           boss_order_key, carrier_hits, count_hits, counted_events, mechanic_cutoff, scrubbed_mechanics, phase_id_at, pull_cutoffs,
                           hit_clusters, pull_rules_filter)
from app.models import CastEvent, Death, EncounterPhase, Fight, FightPlayer, MechanicEvent, Raider, Report, Tier, WipeBlame
from app.routers.mechanics import _mechanic_rows
from app.services.ingestion import SPIRIT_OF_REDEMPTION_BUFF_ID, WIPE_ABILITY_IDS

ANGEL_MS = 20_000      # a death logged this soon after a SoR proc is the angel ending (as the import does)
COLLISION_MS = 500     # restated, not imported: the recount is meant to be independent of the app's code
APP = "http://127.0.0.1:47820"
EGG_BOSS, EGG_KEY, SPLASH, WAVES = "Ula'tek", "egg-hatched", 1307635, 1292403

ap = argparse.ArgumentParser()
ap.add_argument("--boss")
ap.add_argument("--night", help="YYYY-MM-DD: one raid night only")
ap.add_argument("--limit", type=int, default=DEFAULT_DEATH_LIMIT, choices=range(1, MAX_DEATH_LIMIT + 1),
                help="wipe limit (deaths that lose a pull) for what's counted; default: the agreed 2")
ap.add_argument("--no-wcl", action="store_true", help="database checks only (no WCL calls)")
ap.add_argument("-v", action="store_true", help="every detail line, not the first 8 per check")
args = ap.parse_args()

totals = Counter()


def check(status: str, text: str, details=()):
    details = list(details)
    totals[status] += 1
    print(f"  {status:4} {text}")
    for d in details if args.v else details[:8]:
        print(f"         {d}")
    if not args.v and len(details) > 8:
        print(f"         … {len(details) - 8} more (-v)")


def verdict(problems: list, ok_text: str, fail_text: str, status: str = "FAIL"):
    if problems:
        check(status, fail_text.format(n=len(problems)), problems)
    else:
        check("OK", ok_text)


# ---------------------------------------------------------------- scope
db = SessionLocal()
renames = load_renames(db)
tier = db.query(Tier).filter(Tier.is_current == True).first()
reports = db.query(Report).filter(Report.tier_id == tier.id).order_by(Report.report_date).all()
if args.night:
    reports = [r for r in reports if r.report_date.strftime("%Y-%m-%d") == args.night]
fights = [f for r in reports for f in sorted(r.fights, key=lambda f: f.start_time_ms)
          if not args.boss or f.boss_name == args.boss]
by_id = {f.id: f for f in fights}
fids = list(by_id)
night = {f.id: f.report.report_date.strftime("%Y-%m-%d") for f in fights}
raider_name = dict(db.query(Raider.id, Raider.name))
label = lambda f: f"{night[f.id]} {f.boss_name} pull {f.pull_number} ({f.report.wcl_code}#{f.wcl_fight_id})"
sec = lambda f, ms: f"{(ms - f.start_time_ms) / 1000:.0f}s"
deaths = defaultdict(list)
for d in db.query(Death).filter(Death.fight_id.in_(fids)).order_by(Death.time_ms, Death.id):
    deaths[d.fight_id].append(d)
last_death = {fid: next((d.time_ms for d in ds if d.death_order == MAX_DEATH_LIMIT), None) for fid, ds in deaths.items()}
L = args.limit
limit_death = {fid: next((d.time_ms for d in ds if d.death_order == L), None) for fid, ds in deaths.items()}
phase_name = {(p.encounter_id, p.phase_id): p.name.split(":")[0] for p in db.query(EncounterPhase)}

print(f"Raid Review check: {tier.name}, {len(reports)} logs, {len(fights)} pulls"
      + (f", {args.boss}" if args.boss else "") + (f", night {args.night}" if args.night else "")
      + f", counted at a wipe limit of {L} deaths")
w = None
if not args.no_wcl:
    w = client()
    p0, limit = points(w)
    print(f"WCL points: {p0:.0f} / {limit} spent this hour")

# ---------------------------------------------------------------- WCL recount, one log at a time
pull_problems, death_problems, trigger_kills, mech_problems = [], [], [], []
raw_deaths = {}        # fight id -> [[ms, actor, is_sor]] (WCL), for the "no cause" list
expected_lost = {}     # fight id -> (trigger key, ms), recomputed from raw events
mech_pulls = 0
for rep in reports if w else []:
    code = rep.wcl_code
    rpt = w.fetch_report(code)["reportData"]["report"]
    actors = {a["id"]: a for a in rpt["masterData"]["actors"]}
    player = lambda aid: current_name(actors[aid]["name"], renames) if actors.get(aid, {}).get("type") == "Player" else None
    stored = {f.wcl_fight_id: f for f in fights if f.report_id == rep.id}

    # Pulls: every Mythic boss pull of the log (ignored bosses aside) is stored, with its kill flag.
    wcl_pulls = {f["id"]: f for f in rpt["fights"] if f.get("difficulty") == 5 and f.get("kill") is not None
                 and f["name"] not in IGNORED_BOSSES and (not args.boss or f["name"] == args.boss)}
    for wfid, f in wcl_pulls.items():
        if wfid not in stored:
            pull_problems.append(f"{rep.report_date:%Y-%m-%d} {f['name']} ({code}#{wfid}): in WCL, not stored")
        elif bool(f["kill"]) != stored[wfid].is_kill:
            pull_problems.append(f"{label(stored[wfid])}: WCL kill={f['kill']}, stored is_kill={stored[wfid].is_kill}")
    pull_problems += [f"{label(f)}: stored, not a Mythic pull in WCL" for wfid, f in stored.items() if wfid not in wcl_pulls]
    wfids = sorted(set(stored) & set(wcl_pulls))
    if not wfids:
        continue

    # Deaths: the first MAX_DEATH_LIMIT deaths per pull (a battle-rezzed player dying again too); a SoR proc is a death (order 0) not counted
    # toward the limit, counted from the limit after the deaths before it (counts_from).
    evs = defaultdict(list)
    for e in w.fetch_all_deaths(code, wfids):
        if player(e.get("targetID")):
            evs[e["fight"]].append([e["timestamp"], e["targetID"], False])
    for p in w.fetch_buff_applications(code, wfids, [SPIRIT_OF_REDEMPTION_BUFF_ID]):
        if player(p.get("targetID")):
            evs[p["fight"]] = [e for e in evs[p["fight"]]
                               if not (e[1] == p["targetID"] and 0 <= e[0] - p["timestamp"] <= ANGEL_MS)]
            evs[p["fight"]].append([p["timestamp"], p["targetID"], True])
    for wfid in wfids:
        f = stored[wfid]
        raw_deaths[f.id] = evs[wfid]
        expected, n = [], 0
        for t, aid, sor in sorted(evs[wfid], key=lambda e: e[0]):
            if n == MAX_DEATH_LIMIT:
                break
            n += not sor
            expected.append((player(aid), 0 if sor else n, t, n + 1 if sor else n))
        got = [(raider_name[d.raider_id], d.death_order, d.time_ms, d.counts_from) for d in deaths[f.id]]
        if [(e[0], e[1], e[3]) for e in expected] != [(g[0], g[1], g[3]) for g in got] \
                or any(abs(e[2] - g[2]) > 1500 for e, g in zip(expected, got)):
            fmt = lambda xs: ", ".join(f"{n} #{o} {sec(f, t)} (from {c})" for n, o, t, c in xs) or "none"
            death_problems.append(f"{label(f)}: WCL {fmt(expected)} | stored {fmt(got)}")

    # Wipe triggers from raw events: the NPC's first hit (or its nth cast) in the trigger's phases, before the
    # MAX_DEATH_LIMIT-th death, is stored; it loses the pull at limits above the deaths before its stored moment
    # (lost_at_ms: the egg's end, up to LATE_HIT_MS before the hit; lost_from_deaths). The earliest trigger counts.
    for boss, triggers in WIPE_TRIGGERS.items():
        tfids = [wfid for wfid in wfids if stored[wfid].boss_name == boss]
        for t in triggers if tfids else ():
            npcs = [aid for aid, a in actors.items() if a.get("gameID") == t.npc_game_id]
            if not npcs:
                continue
            moment = {}
            if t.burst_debuff:   # The Coiled Altar's orbs: the first Venom Rupture wave no Sever or phase change explains
                deb = w.fetch_debuff_events(code, tfids, list(dict.fromkeys(i for i in (t.burst_debuff, *t.swap, t.pop_debuff) if i)))
                casts = w.fetch_enemy_casts(code, tfids, list(t.skip_casts))
                for wfid in tfids:
                    b = orb_bursts(t, [e for e in deb if e["fight"] == wfid], [e for e in casts if e["fight"] == wfid],
                                   json.loads(stored[wfid].phase_starts or "[]"))
                    if b:
                        moment[wfid] = b[0]
            elif t.cast_id:
                n_casts = Counter()
                for e in sorted(w.fetch_enemy_casts(code, tfids, [t.cast_id]), key=lambda e: e["timestamp"]):
                    who = (e["fight"], e.get("sourceID"), e.get("sourceInstance"))
                    if e.get("sourceID") in npcs and e.get("abilityGameID") == t.cast_id and e["fight"] not in moment:
                        n_casts[who] += 1
                        if n_casts[who] == t.nth_cast:
                            moment[e["fight"]] = e["timestamp"]
            else:
                moment = {wfid: hit[0] for wfid, hit in w.fetch_first_hits(code, tfids, npcs).items()}
            for wfid, at in moment.items():
                f = stored[wfid]
                if phase_id_at(json.loads(f.phase_starts or "[]"), at) not in t.phases:
                    continue
                if f.is_kill:
                    trigger_kills.append(f"{label(f)}: {t.label} at {sec(f, at)}")
                elif (last_death.get(f.id) is None or last_death[f.id] > at) and \
                        (f.id not in expected_lost or expected_lost[f.id][1] > at):
                    expected_lost[f.id] = (t.key, at)

    # Mechanic events: what WCL's raw events say should be stored (damage/debuff with the tick rules,
    # collisions, carrier hits) vs the rows stored, per pull, mechanic and player.
    for boss, mechanics in BOSS_MECHANICS.items():
        bfids = [wfid for wfid in wfids if stored[wfid].boss_name == boss]
        if not bfids:
            continue
        mech_pulls += len(bfids)
        expected = Counter()
        for kind, fetch in (("damage", w.fetch_damage_taken_by_ability), ("debuff", w.fetch_debuff_applications)):
            ids = sorted({aid for m in mechanics for k, aid in m.sources if k == kind})
            for e in fetch(code, bfids, ids) if ids else ():
                m = next((m for m in mechanics if (kind, e.get("abilityGameID")) in m.sources), None)
                if m and player(e.get("targetID")) and not (m.ticks_only and not e.get("tick")) \
                        and not (m.skip_ticks and e.get("tick")):
                    expected[(e["fight"], m.key, player(e["targetID"]))] += 1
        for m in mechanics:
            trig = sorted({aid for k, aid in m.sources if k == "collision"})
            if trig:
                lands = defaultdict(list)
                for e in w.fetch_debuff_applications(code, bfids, trig):
                    if e.get("type") == "applydebuff":
                        lands[e["fight"]].append((e["timestamp"], e["targetID"]))
                for wfid, es in lands.items():
                    groups = []
                    for t, aid in sorted(es):
                        if groups and t - groups[-1][0] <= COLLISION_MS:
                            groups[-1][1].add(aid)
                        else:
                            groups.append((t, {aid}))
                    for _, who in groups:
                        if len(who) >= 2:
                            for aid in who:
                                if player(aid):
                                    expected[(wfid, m.key, player(aid))] += 1
            hit_ids = [aid for k, aid in m.sources if k == "carrier-hit"]
            if hit_ids and m.carrier_debuff:
                dmg = w.fetch_damage_taken_by_ability(code, bfids, hit_ids)
                deb = w.fetch_debuff_events(code, bfids, [m.carrier_debuff])
                for wfid in bfids:
                    for e in carrier_hits([e for e in dmg if e["fight"] == wfid], [e for e in deb if e["fight"] == wfid],
                                          m.carrier_debuff):
                        if player(e.get("targetID")):
                            expected[(wfid, m.key, player(e["targetID"]))] += 1
        got = Counter()
        for fid, key, rid in db.query(MechanicEvent.fight_id, MechanicEvent.mechanic, MechanicEvent.raider_id).filter(
                MechanicEvent.fight_id.in_([stored[x].id for x in bfids])):
            got[(by_id[fid].wcl_fight_id, key, raider_name[rid])] += 1
        for k in sorted(set(expected) | set(got), key=str):
            if expected[k] != got[k]:
                mech_problems.append(f"{label(stored[k[0]])}: {k[1]}, {k[2]}: WCL {expected[k]}, stored {got[k]}")

# ---------------------------------------------------------------- pulls
print("\n== Pulls")
if w:
    verdict(pull_problems, f"every Mythic pull in WCL is stored, kills match ({len(fights)} pulls)",
            "{n} pulls differ from WCL")
else:
    print("  (skipped: --no-wcl)")

# ---------------------------------------------------------------- deaths
print("\n== Deaths")
if w:
    verdict(death_problems, f"stored deaths (first {MAX_DEATH_LIMIT}, counts_from) match WCL's Deaths + Spirit of Redemption on every pull",
            "{n} pulls: stored deaths differ from WCL")
problems = []
for fid, ds in deaths.items():
    f = by_id[fid]
    for d in ds:
        must = d.ability_id in WIPE_ABILITY_IDS
        if d.is_wipe_wipe and not (must or f.is_wipe_wipe):
            problems.append(f"{label(f)}: {raider_name[d.raider_id]} flagged a wipe-wipe for no reason")
        if must and not d.is_wipe_wipe:
            problems.append(f"{label(f)}: {raider_name[d.raider_id]} died to the enrage, not flagged")
verdict(problems, "deaths flagged as wipe-wipes (mass wipe, enrage) all have a reason, and every enrage death is",
        "{n} deaths flagged wrong")
# Counted at the limit: at most L of the deaths (+ SoRs before the L-th), none after the pull was lost.
cut = pull_cutoffs(db, fids, L)
problems = []
for d, f in db.query(Death, Fight).join(Fight).filter(Death.fight_id.in_(fids), counted_deaths(L)):
    if d.counts_from > L or (f.id in cut and d.time_ms > cut[f.id]):
        problems.append(f"{label(f)}: {raider_name[d.raider_id]} #{d.death_order} at {sec(f, d.time_ms)} counted, "
                        f"pull lost at {sec(f, cut[f.id]) if f.id in cut else '-'}")
verdict(problems, f"counted deaths at {L}: only the first {L}, none after the pull was lost", "{n} deaths counted wrong")
# A higher limit never counts fewer deaths in a pull (a viper judged at another moment than its cut did, 2026-10-30).
per_limit = {n: Counter(fid for fid, in db.query(Death.fight_id).join(Fight).filter(Death.fight_id.in_(fids), counted_deaths(n)))
             for n in range(1, MAX_DEATH_LIMIT + 1)}
verdict([f"{label(by_id[fid])}: {per_limit[n - 1][fid]} deaths at {n - 1}, {per_limit[n][fid]} at {n}"
         for n in range(2, MAX_DEATH_LIMIT + 1) for fid in fids if per_limit[n][fid] < per_limit[n - 1][fid]],
        "a higher wipe limit never counts fewer deaths in a pull", "{n} pull steps count fewer deaths at a higher limit")
verdict([f"{label(by_id[d.fight_id])}: {raider_name[d.raider_id]}" for ds in deaths.values() for d in ds if d.ability_id is None],
        "every death has a killing ability", "{n} deaths with no killing ability (shown as Unknown)", "LOOK")

# ---------------------------------------------------------------- wipes
print("\n== Wipes (is each pull lost at the right moment?)")
problems = []
for f in fights:
    if f.lost_at_ms is None:
        continue
    if f.is_kill:
        problems.append(f"{label(f)}: a kill marked lost to {f.lost_to}")
    if not f.start_time_ms <= f.lost_at_ms <= f.end_time_ms:
        problems.append(f"{label(f)}: lost at {f.lost_at_ms}, outside the pull")
    before = 1 + sum(d.death_order > 0 and d.time_ms <= f.lost_at_ms for d in deaths[f.id])
    if f.lost_from_deaths is None or not before == f.lost_from_deaths <= MAX_DEATH_LIMIT:
        problems.append(f"{label(f)}: lost to {f.lost_to} at {sec(f, f.lost_at_ms)} from {f.lost_from_deaths} deaths, "
                        f"but {before - 1} died before it")
verdict(problems, "no kill marked lost; every wipe-trigger moment is inside its pull, its limit after the deaths before it",
        "{n} pulls with an impossible loss")
if w:
    problems = []
    trigger_pulls = [f for f in fights if f.boss_name in WIPE_TRIGGERS and not f.is_kill]
    for f in trigger_pulls:
        exp, got = expected_lost.get(f.id), (f.lost_to, f.lost_at_ms, f.lost_from_deaths) if f.lost_to else None
        if exp and not got:
            problems.append(f"{label(f)}: {exp[0]} at {sec(f, exp[1])} should lose the pull; not stored")
        elif got and not exp:
            problems.append(f"{label(f)}: stored lost to {got[0]} at {sec(f, got[1])}; raw events say no")
        # Stored may be earlier than the first hit: at the cause's egg end (up to LATE_HIT_MS before it).
        # lost_from_deaths is checked against that stored moment above.
        elif exp and (exp[0] != got[0] or not exp[1] - LATE_HIT_MS <= got[1] <= exp[1]):
            problems.append(f"{label(f)}: stored {got[0]} at {sec(f, got[1])}, raw events {exp[0]} at {sec(f, exp[1])}")
    verdict(problems, f"wipe triggers recomputed from raw WCL events match the stored ones ({len(trigger_pulls)} wipes, "
            f"{len(expected_lost)} with a trigger: {dict(Counter(k for k, _ in expected_lost.values()))}, "
            f"from deaths {dict(sorted(Counter(by_id[fid].lost_from_deaths for fid in expected_lost if by_id[fid].lost_from_deaths).items()))})",
            "{n} pulls: stored wipe trigger differs from WCL")
    verdict(trigger_kills, "no kill had a wipe trigger in its phases",
            "{n} kills had a wipe trigger in its phases (the rule says that loses the pull)", "LOOK")
no_cause = []
for f in fights:
    if f.is_kill or (f.lost_at_ms is not None and (f.lost_from_deaths or 1) <= L) or f.is_wipe_wipe \
            or limit_death.get(f.id) is not None \
            or any(d.ability_id in WIPE_ABILITY_IDS for d in deaths[f.id]):
        continue
    pct = f"{f.fight_pct:.0f}% left" if f.fight_pct is not None else "? left"
    raw = f", WCL deaths {sum(not e[2] for e in raw_deaths[f.id])}" if f.id in raw_deaths else ""
    no_cause.append(f"{label(f)}: {f.duration_ms // 1000}s, {pct}, stored deaths {len(deaths[f.id])}{raw}")
verdict(no_cause, f"every wipe is lost by its death #{L}, a wipe trigger, a mass wipe or the enrage",
        f"{{n}} wipes with fewer than {L} deaths and no trigger (wipe called / reset, or a trigger missed?)", "LOOK")
verdict([f"{label(by_id[c.fight_id])}: {raider_name[c.raider_id]} {c.ability_name} at {sec(by_id[c.fight_id], c.time_ms)}"
         for c in db.query(CastEvent).join(Fight).filter(CastEvent.fight_id.in_(fids), counted_casts(L))
         if c.fight_id in cut and c.time_ms > cut[c.fight_id]],
        f"no defensive or potion counted at {L} after its pull was lost", "{n} defensives/potions counted after the pull was lost")
# Stored: deaths_before = WCL death events (SoR left out, a battle-rezzed player again) before the cast.
problems = []
for c in db.query(CastEvent).filter(CastEvent.fight_id.in_(fids)):
    exp = sum(not s and t < c.time_ms for t, _, s in raw_deaths[c.fight_id]) if c.fight_id in raw_deaths else c.deaths_before
    if exp != c.deaths_before or c.deaths_before >= MAX_DEATH_LIMIT:
        problems.append(f"{label(by_id[c.fight_id])}: {raider_name[c.raider_id]} {c.ability_name} at "
                        f"{sec(by_id[c.fight_id], c.time_ms)}: {c.deaths_before} deaths before, WCL {exp}")
verdict(problems, f"every stored defensive/potion has the right death events before it (< {MAX_DEATH_LIMIT})"
        + ("" if w else ", WCL not checked"), "{n} defensives/potions with the wrong deaths before")

# ---------------------------------------------------------------- mechanics
print("\n== Mechanics")
if w:
    verdict(mech_problems, f"stored mechanic events match a recount of WCL's raw events ({mech_pulls} pulls)",
            "{n} pull/mechanic/player rows differ from WCL's raw events")

# What the app counts, the way the Mechanics page does (cutoff, per-pull rules, excluded roles).
counts = mechanic_cutoff(db, fids, L)
keep = pull_rules_filter(db, fids, counts)
role = {(fp.fight_id, fp.raider_id): fp.role for fp in db.query(FightPlayer).filter(FightPlayer.fight_id.in_(fids))}
main_role = dict(db.query(Raider.id, Raider.role))
active = {rid for (rid,) in db.query(Raider.id).filter(Raider.is_active == True)}
stored_ev = db.query(MechanicEvent).filter(MechanicEvent.fight_id.in_(fids)).all()
# One rule with "wipes caused" (owner, 2026-10-27): on a pull lost to a trigger with a `mechanic` (the
# viper -> egg hatched), that column = exactly the pull's wipe_blames (by hand too, any role).
blame_col = {}   # fight -> mechanic key
for f in fights:
    t = next((t for t in WIPE_TRIGGERS.get(f.boss_name, []) if t.key == f.lost_to), None)
    if t and t.mechanic and cut.get(f.id) == f.lost_at_ms:
        blame_col[f.id] = t.mechanic
blamed_by_fight = defaultdict(set)
for b in db.query(WipeBlame).filter(WipeBlame.fight_id.in_(blame_col)):
    blamed_by_fight[b.fight_id].add(b.raider_id)
counted = []   # MechanicEvent rows the app counts
scrubbed = scrubbed_mechanics(db, fids)   # taken off a pull by hand: not counted for anyone
for e in stored_ev:
    if (e.fight_id, e.mechanic) in scrubbed:
        continue
    m = next((m for m in BOSS_MECHANICS.get(by_id[e.fight_id].boss_name, []) if m.key == e.mechanic), None)
    if m and blame_col.get(e.fight_id) == e.mechanic:
        continue   # replaced by the blames below
    if m and counts(e.fight_id, e.raider_id, e.time_ms) and keep(e.fight_id, e.mechanic, e.ability_id, e.raider_id, e.time_ms) \
            and (role.get((e.fight_id, e.raider_id)) or main_role.get(e.raider_id)) not in m.exclude_roles:
        counted.append(e)
for fid, key in blame_col.items():   # one hit per blamed player, at the loss
    for rid in blamed_by_fight[fid]:
        counted.append(MechanicEvent(fight_id=fid, raider_id=rid, mechanic=key, time_ms=by_id[fid].lost_at_ms,
                                     ability_id=WAVES if "caustic" in (by_id[fid].lost_cause or "").split(",") else 0))
times = defaultdict(list)
for e in counted:
    times[(e.fight_id, e.raider_id, e.mechanic)].append(e.time_ms)
hits = {k: count_hits(ts) for k, ts in times.items()}

# The rules, checked on what's counted (docs/data-rules.md, Mechanics).
problems = []
cut_by_fight = cut
blamed = {(b.fight_id, b.raider_id) for b in db.query(WipeBlame).filter(WipeBlame.fight_id.in_(fids))}
soaks = {f.id: json.loads(f.soak_times) for f in fights if f.soak_times}
# Collisions inside the soak window count (owner, 2026-10-26): their players' events up to HIT_MERGE_MS after.
collisions = defaultdict(list)
for e in stored_ev:
    if e.detail and e.detail.startswith("collided"):
        collisions[(e.fight_id, e.raider_id, e.mechanic, e.ability_id)].append(e.time_ms)
collided_at = lambda e: any(c <= e.time_ms <= c + HIT_MERGE_MS for c in collisions[(e.fight_id, e.raider_id, e.mechanic, e.ability_id)])
for e in counted:
    f = by_id[e.fight_id]
    limit = cut_by_fight.get(f.id)
    if limit is not None and e.time_ms > limit + (500 if (f.id, e.raider_id) in blamed and f.lost_at_ms == limit else 0):
        problems.append(f"{label(f)}: {e.mechanic} {raider_name[e.raider_id]} at {sec(f, e.time_ms)}, after the pull was lost")
    m = next(m for m in BOSS_MECHANICS[f.boss_name] if m.key == e.mechanic)
    if m.soak and e.ability_id in m.soak[1] and not collided_at(e) and any(s - SOAK_BEFORE_MS <= e.time_ms <= s + SOAK_AFTER_MS for s in soaks.get(f.id, ())):
        problems.append(f"{label(f)}: {e.mechanic} {raider_name[e.raider_id]} at {sec(f, e.time_ms)}, inside the soak")
firsts = defaultdict(set)
for e in counted:
    m = next(m for m in BOSS_MECHANICS[by_id[e.fight_id].boss_name] if m.key == e.mechanic)
    if blame_col.get(e.fight_id) != e.mechanic and any(aid == e.ability_id for aid, _ in m.first_players):
        firsts[(e.fight_id, e.mechanic, e.ability_id)].add(e.raider_id)
for (fid, key, aid), who in firsts.items():
    m = next(m for m in BOSS_MECHANICS[by_id[fid].boss_name] if m.key == key)
    n = dict(m.first_players)[aid]
    if len(who) > n:
        problems.append(f"{label(by_id[fid])}: {key} counts {len(who)} players for ability {aid}, rule says first {n}")
verdict(problems, "counted hits follow the rules: nothing after the pull was lost, no soak, first-n players",
        "{n} counted hits break a rule")

# The app's own counted events (every page uses counted_events): on a pull lost to a viper, the egg column
# names exactly the players blamed for it.
problems = []
app_col = defaultdict(set)
for e in counted_events(db, list(blame_col), limit=L):
    if e.mechanic == blame_col[e.fight_id]:
        app_col[e.fight_id].add(e.raider_id)
for fid in blame_col:
    if app_col[fid] != blamed_by_fight[fid]:
        problems.append(f"{label(by_id[fid])}: {blame_col[fid]} counts {sorted(raider_name[r] for r in app_col[fid])}, "
                        f"blamed {sorted(raider_name[r] for r in blamed_by_fight[fid])}")
verdict(problems, f"on {len(blame_col)} pulls lost to a wipe trigger, its Mechanics column = the players blamed",
        "{n} pulls where the Mechanics column and the wipe blames differ")

# `same_as` (owner, 2026-10-26): a hit in both columns (Caustic Waves hatching an egg) counts once in the total.
twice = defaultdict(int)   # (fight, raider) -> hits counted in two columns
for (fid, rid, key), ts in times.items():
    m = next(m for m in BOSS_MECHANICS[by_id[fid].boss_name] if m.key == key)
    if m.same_as:
        others = [e.time_ms for e in counted if e.fight_id == fid and e.raider_id == rid
                  and e.mechanic == m.same_as[0] and e.ability_id == m.same_as[1]]
        twice[(fid, rid)] += sum(any(s <= t <= s + HIT_MERGE_MS for s in others for (t,) in hit)
                                 for hit in hit_clusters([(t,) for t in ts]))

# Mechanics page totals = the count above (same rules, the page's own code).
problems, page_rows = [], {}
for boss in sorted({f.boss_name for f in fights if f.boss_name in BOSS_MECHANICS}, key=boss_order_key):
    rows = _mechanic_rows(db, tier.id, boss, args.night, L)
    page_rows[boss] = rows
    for r in rows:
        for m in BOSS_MECHANICS[boss]:
            if m.sources[0][0] == "death" or r["counts"][m.key] is None:
                continue
            mine = sum(n for (fid, rid, key), n in hits.items() if rid == r["raider"].id and key == m.key
                       and by_id[fid].boss_name == boss)
            if mine != r["counts"][m.key]:
                problems.append(f"{boss} {m.label}, {r['raider'].name}: page {r['counts'][m.key]}, recount {mine}")
        both = sum(n for (fid, rid), n in twice.items() if rid == r["raider"].id and by_id[fid].boss_name == boss)
        if r["total"] != sum(n or 0 for n in r["counts"].values()) - both:
            problems.append(f"{boss} total, {r['raider'].name}: page {r['total']}, "
                            f"columns {sum(n or 0 for n in r['counts'].values())} - {both} in two columns")
if not args.boss or args.boss in BOSS_MECHANICS:
    verdict(problems, "Mechanics page totals = a recount of the stored events with the rules",
            "{n} Mechanics page cells differ from the recount")

# Ula'tek's eggs per raid night: what's counted, and how pulls were lost.
egg_fights = [f for f in fights if f.boss_name == EGG_BOSS]
if egg_fights:
    print(f"\n  {EGG_BOSS} eggs per night (counted hits; collisions = moments 2+ eggs cracked together)")
    print(f"  {'night':11}{'pulls':>6}{'wipes':>6}{'splashed':>9}{'collisions':>11}{'3+ players':>11}"
          f"{'hatched by waves':>17}{'lost to viper':>14}  causes")
    for n in sorted({night[f.id] for f in egg_fights}):
        nf = [f for f in egg_fights if night[f.id] == n]
        ids = {f.id for f in nf}
        ev = [e for e in counted if e.fight_id in ids and e.mechanic == EGG_KEY]
        splashed = sum(1 for (fid, rid, key) in {(e.fight_id, e.raider_id, e.mechanic) for e in ev
                                                 if e.ability_id == SPLASH and not (e.detail or "").startswith("collided")})
        groups = Counter((e.fight_id, e.time_ms) for e in ev if (e.detail or "").startswith("collided"))
        hatched = len({(e.fight_id, e.raider_id) for e in ev if e.ability_id == WAVES})
        vipers = [f for f in nf if f.lost_to == "viper"]
        causes = Counter(f.lost_cause or "unknown" for f in vipers)
        print(f"  {n:11}{len(nf):>6}{sum(not f.is_kill for f in nf):>6}{splashed:>9}{len(groups):>11}"
              f"{sum(c >= 3 for c in groups.values()):>11}{hatched:>17}{len(vipers):>14}  "
              + ", ".join(f"{k} {v}" for k, v in causes.most_common()))
    big = [f"{label(by_id[fid])}: {c} players at {sec(by_id[fid], t)}"
           for (fid, t), c in Counter((e.fight_id, e.time_ms) for e in stored_ev
                                      if e.mechanic == EGG_KEY and (e.detail or "").startswith("collided")).items() if c >= 3]
    verdict(big, "no egg collision involves 3+ players", "{n} egg collisions with 3+ players (possible, but rare)", "LOOK")

# ---------------------------------------------------------------- outliers per night
print("\n== Outliers per night (hits per pull vs the boss's tier rate; 5+ pulls that night)")
problems = []
pulls_by = Counter((f.boss_name, night[f.id]) for f in fights)
wipes_by = Counter((f.boss_name, night[f.id]) for f in fights if not f.is_kill)
furthest = defaultdict(int)
for f in fights:
    furthest[(f.boss_name, night[f.id])] = max(furthest[(f.boss_name, night[f.id])], f.last_phase or 0)
enc = {f.boss_name: f.encounter_id for f in fights}
for boss in sorted({f.boss_name for f in fights}, key=boss_order_key):
    per_night = defaultdict(Counter)   # mechanic label -> night -> hits
    for (fid, rid, key), n in hits.items():
        if by_id[fid].boss_name == boss:
            per_night[key][night[fid]] += n
    deaths_n = Counter(night[d.fight_id] for d in db.query(Death).join(Fight).filter(Death.fight_id.in_(fids), counted_deaths(L))
                       if by_id[d.fight_id].boss_name == boss and not by_id[d.fight_id].is_kill)
    series = [(m.label, per_night[m.key], pulls_by) for m in BOSS_MECHANICS.get(boss, []) if m.sources[0][0] != "death"]
    series.append(("deaths", deaths_n, wipes_by))
    nights_b = sorted(n for b, n in pulls_by if b == boss)
    for name, by_night, base in series:
        total, pulls = sum(by_night.values()), sum(base[(boss, n)] for n in nights_b)
        if not pulls or not total:
            continue
        rate = total / pulls
        for n in nights_b:
            p = base[(boss, n)]
            if p < 5:
                continue
            r = by_night[n] / p
            ph = phase_name.get((enc[boss], furthest[(boss, n)]), f"phase {furthest[(boss, n)]}")
            if by_night[n] >= 5 and r >= 2 * rate:
                problems.append(f"{boss} {n}, {name}: {r:.2f}/pull vs {rate:.2f} usual ({by_night[n]} in {p} pulls)")
            elif by_night[n] == 0 and rate * p >= 5:
                problems.append(f"{boss} {n}, {name}: none in {p} pulls, ~{rate * p:.0f} usual "
                                f"(reached {ph}: data missing, or not that far?)")
verdict(problems, "no night is far from its boss's usual rate", "{n} nights stand out", "LOOK")

# ---------------------------------------------------------------- pages
print("\n== Pages (Mechanics page vs each raider's Mechanics tab)")
try:
    httpx.get(f"{APP}/dashboard", timeout=5)
    up = True
except httpx.HTTPError:
    up = False
if not up:
    print("  (skipped: the app isn't running)")
elif guilds.selected_id() != GUILD:
    print(f"  (skipped: the app shows {guilds.label(guilds.selected_id())}, not this guild)")
else:
    problems, pages = [], {}
    for boss, rows in page_rows.items():
        boss_html = re.escape(boss.replace("'", "&#39;"))
        for r in rows:
            rid = r["raider"].id
            if rid not in pages:
                html = httpx.get(f"{APP}/raiders/{rid}?tier_id={tier.id}", cookies={"rr_deaths": str(L)}, timeout=30).text
                pages[rid] = re.search(r'id="mechanicsTab".*?<!-- Tool Usage -->', html, re.S).group(0)
            tab = sum(len(re.findall(r'class="mech-hit"', g)) for g in re.findall(
                rf'<tbody class="mech-group" data-boss="{boss_html}"[^>]*>.*?</tbody>\s*</table>', pages[rid], re.S))
            cols = sum(n or 0 for n in r["counts"].values())   # the tab lists a two-column hit under both
            if not args.night and tab != cols:
                problems.append(f"{boss}, {r['raider'].name}: tab {tab}, page columns {cols}")
    if args.night:
        print("  (skipped with --night: the raider tab shows the whole tier)")
    else:
        verdict(problems, f"every raider's Mechanics tab matches the Mechanics page ({len(pages)} raiders)",
                "{n} raider tabs differ from the Mechanics page")

print(f"\nSummary: {totals['OK']} OK, {totals['FAIL']} FAIL, {totals['LOOK']} LOOK")
if w:
    print(f"WCL points: {points(w)[0] - p0 - 2:.0f} spent by this check")
sys.exit(1 if totals["FAIL"] else 0)
