"""The rule tester (owner, 2026-12-25: the plan's rule-tester view): one pull, the site's stored records of
the boss's mechanics in it with the rule's verdict on each, and everything that hit the players in the pull,
read straight from Warcraft Logs. For finding a new boss's ability ids and patterns and for tuning a boss's
rules on the site (docs/adding-a-mechanic.md), where the dev scripts did it.

The verdicts come from the engine's own functions (app/mechanics.py: the Mechanics page counts by the same
ones), so the page says why the Mechanics page counts what it counts. The only row written here is the kept
read of a pull (`tester_pulls`), which stays until an admin removes it from the page."""
import json
import re
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func

from app import mechanics as M
from app.death_limit import DEFAULT_DEATH_LIMIT, counted_deaths
from app.difficulty import NAMES, TRACKED
from app.models import Death, Fight, FightPlayer, MechanicEvent, Raider, Report, TesterPull, WipeBlame

REPORT_CODE_RE = re.compile(r"(?<![A-Za-z0-9])(?:warcraftlogs\.com/reports/)?([A-Za-z0-9]{16})(?![A-Za-z0-9])")
FIGHT_IN_LINK_RE = re.compile(r"[#?&]fight=(\d+)")     # ...reports/<code>#fight=3, or ?fight=3

COUNTED, JOINED, LEFT_OUT = "counted", "joined", "left out"
ROLE_WORDS = {"tank": "tanks", "healer": "healers", "dps": "damage dealers"}


# --- Addresses and words ---

def report_code(text: str) -> Optional[str]:
    """The code in a report's address on Warcraft Logs (or a bare code); None if there is none."""
    found = REPORT_CODE_RE.search(text or "")
    return found.group(1) if found else None


def fight_in_link(text: str) -> Optional[int]:
    """The pull an address opens (`&fight=<n>`), if it names one."""
    found = FIGHT_IN_LINK_RE.search(text or "")
    return int(found.group(1)) if found else None


def ordinal(n: int) -> str:
    if 10 <= n % 100 <= 20:
        return f"{n}th"
    return f"{n}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th') }"


def difficulty_name(difficulty_id) -> str:
    """By name, as everywhere (owner's rule); what the site doesn't track says so."""
    return NAMES.get(difficulty_id, "Not tracked")


def clock(ms: int) -> str:
    """A time in a pull as m:ss."""
    seconds = max(0, int(ms)) // 1000
    return f"{seconds // 60}:{seconds % 60:02d}"


def mechanic_data(m) -> dict:
    """A rule's definition, as the tester shows it (admins tune them: docs/adding-a-mechanic.md)."""
    return {"key": m.key, "label": m.label, "note": m.note,
            "sources": [[kind, aid] for kind, aid in m.sources],
            "excludes": list(m.exclude_roles), "application_gap_ms": m.application_gap_ms,
            "ticks_only": m.ticks_only, "skip_ticks": m.skip_ticks, "carrier_debuff": m.carrier_debuff,
            "first_players": [[aid, n] for aid, n in m.first_players],
            "soak": [m.soak[0], list(m.soak[1])] if m.soak else None,
            "same_as": list(m.same_as), "difficulties": [difficulty_name(d) for d in m.difficulties],
            "unless_marked": list(m.unless_marked), "after_marked": list(m.after_marked),
            "wave": list(m.wave) if m.wave else None,
            "not_with": [[aid, before, after] for aid, before, after in m.not_with]}


def _iso_ms(ms: Optional[int]) -> Optional[str]:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat() if ms else None


def rules_of(boss: str) -> list:
    """The boss's rules, as the Mechanics page lists its columns (hits_in_pulls counts by the same list)."""
    return M.BOSS_MECHANICS.get(boss, [])


# --- Stored: what the site holds of a report and of one of its pulls ---

def stored_report(db, report: Report) -> dict:
    """An imported report as the tester lists it: its pulls with what the site holds of each."""
    pulls = []
    held = dict(db.query(MechanicEvent.fight_id, func.count(MechanicEvent.id))
                .join(Fight, Fight.id == MechanicEvent.fight_id)
                .filter(Fight.report_id == report.id).group_by(MechanicEvent.fight_id).all())
    sized = dict(db.query(FightPlayer.fight_id, func.count(FightPlayer.id))
                 .join(Fight, Fight.id == FightPlayer.fight_id)
                 .filter(Fight.report_id == report.id).group_by(FightPlayer.fight_id).all())
    for fight in (db.query(Fight).filter(Fight.report_id == report.id)
                  .order_by(Fight.start_time_ms, Fight.wcl_fight_id).all()):
        pulls.append({
            "id": fight.id, "wcl_fight_id": fight.wcl_fight_id, "boss": fight.boss_name,
            "difficulty": difficulty_name(fight.difficulty), "difficulty_id": fight.difficulty,
            "kill": bool(fight.is_kill), "fight_pct": fight.fight_pct, "phase": fight.last_phase,
            "duration_ms": fight.duration_ms or ((fight.end_time_ms or 0) - (fight.start_time_ms or 0)),
            "start_ms": fight.start_time_ms, "imported": True, "size": sized.get(fight.id, 0),
            "records": held.get(fight.id, 0),
            "rules": len(rules_of(fight.boss_name)),
        })
    return {"source": "imported", "code": report.wcl_code, "title": report.title,
            "when": report.report_date.isoformat() if report.report_date else None, "pulls": pulls}


def _players(db, fight: Fight) -> dict:
    """{raider id: id, name, class and the role played in this pull}: who the site saw in the pull
    (FightPlayer), plus anyone with a record in it."""
    players = {}
    for raider, role in (db.query(Raider, FightPlayer.role)
                         .join(FightPlayer, FightPlayer.raider_id == Raider.id)
                         .filter(FightPlayer.fight_id == fight.id).order_by(Raider.name)):
        players[raider.id] = {"id": raider.id, "name": raider.name, "class": raider.class_name,
                              "role": role or raider.role}
    others = (db.query(Raider).join(MechanicEvent, MechanicEvent.raider_id == Raider.id)
              .filter(MechanicEvent.fight_id == fight.id))
    if players:
        others = others.filter(Raider.id.notin_(list(players)))
    for raider in others.order_by(Raider.name):
        players[raider.id] = {"id": raider.id, "name": raider.name, "class": raider.class_name, "role": raider.role}
    return players


def _header(fight: Fight, report: Optional[Report], size: int = 0) -> dict:
    start = fight.start_time_ms or 0
    return {"id": fight.id, "wcl_fight_id": fight.wcl_fight_id,
            "code": report.wcl_code if report else None, "title": report.title if report else None,
            "when": report.report_date.isoformat() if report and report.report_date else None,
            "boss": fight.boss_name, "difficulty": difficulty_name(fight.difficulty),
            "difficulty_id": fight.difficulty, "kill": bool(fight.is_kill), "fight_pct": fight.fight_pct,
            "phase": fight.last_phase, "start_ms": start,
            "duration_ms": fight.duration_ms or ((fight.end_time_ms or 0) - start),
            "size": size, "imported": True}


def _lost(db, fight: Fight, limit: int) -> Optional[dict]:
    """When the pull counts as lost at this wipe limit and why (pull_cutoffs: its limit-th death, or a wipe
    trigger that came first). None: the pull never got that far."""
    at = M.pull_cutoffs(db, [fight.id], limit).get(fight.id)
    if at is None:
        return None
    start = fight.start_time_ms or 0
    if M.trigger_losses(db, [fight.id], limit).get(fight.id) == at:
        trigger = next((t for t in M.WIPE_TRIGGERS.get(fight.boss_name, []) if t.key == fight.lost_to), None)
        # The trigger's own label ("Viper spawned"), as the site words it elsewhere.
        return {"time_ms": at - start, "kind": "trigger", "text": trigger.label if trigger else "a wipe trigger",
                "cause": M.cause_text(trigger, fight.lost_cause)}
    return {"time_ms": at - start, "kind": "death", "text": f"its {ordinal(limit)} death"}


def _deaths(db, fight: Fight, rules: list, players: dict, limit: int) -> list:
    """The pull's deaths: whether each counts toward the wipe limit at this limit, and whether a death rule
    (a killing blow the site tracks) counts it, as hits_in_pulls does."""
    toward = {d_id for d_id, in (db.query(Death.id).join(Fight)
                                 .filter(Death.fight_id == fight.id, counted_deaths(limit)))}
    death_rules = [(m, M.death_ability_ids(m)) for m in rules if M.death_ability_ids(m)]
    roles = {rid: p["role"] for rid, p in players.items()}
    start = fight.start_time_ms or 0
    out = []
    for d in (db.query(Death).filter(Death.fight_id == fight.id)
              .order_by(Death.time_ms, Death.death_order, Death.id)):
        rule = next((m for m, ids in death_rules
                     if d.ability_id in ids and roles.get(d.raider_id) not in m.exclude_roles), None)
        if rule and not M.marked_deaths(db, [(fight.id, d.raider_id, d.time_ms or 0, rule)])[0]:
            rule = None      # died from it without the mark before: not this rule's death
        out.append({"id": d.id, "raider_id": d.raider_id,
                    "raider": players.get(d.raider_id, {}).get("name") or f"player {d.raider_id}",
                    "time_ms": (d.time_ms or 0) - start, "ability": d.ability_name, "ability_id": d.ability_id,
                    "order": d.death_order, "counts": d.id in toward, "wipe_wipe": bool(d.is_wipe_wipe),
                    "mechanic": rule.label if rule else None, "counted_as": rule is not None and d.id in toward})
    return out


def _totals(counted: dict, rules: list, players: dict, fight_id: int) -> list:
    """Per player, the hits the Mechanics page counts in this pull (hits_in_pulls): one column per rule of the
    boss, as on that page; None where their role in the pull isn't counted for it. The total counts a hit that
    is in two columns (a rule's same_as) once."""
    rows = []
    for rid, p in players.items():
        role = counted["pull_role"].get((rid, fight_id)) or p["role"]
        hits = {}
        for m in rules:
            judged = (rid, m.key, fight_id) in counted["blamed"] or role not in m.exclude_roles
            hits[m.key] = counted["hits"].get((rid, m.key), 0) if judged else None
        twice = counted["twice"].get(rid, 0)
        rows.append({"raider_id": rid, "raider": p["name"], "role": role, "hits": hits,
                     "total": sum(n for n in hits.values() if n is not None) - twice, "twice": twice,
                     "damage": counted["avoidable"].get(rid, 0) - counted["twice_damage"].get(rid, 0)})
    rows.sort(key=lambda row: (-row["total"], row["raider"]))
    return rows


def _records(db, fight: Fight, players: dict, lost: Optional[dict], limit: int) -> list:
    """Every record the site holds of the pull, each with the rule's verdict on it. A record counts when the
    engine counts it (counted_events: the list every page counts); the others say which rule left them out.
    Records of one hit (of the same instant, or within a rule's application gap) are joined."""
    counts = M.mechanic_cutoff(db, [fight.id], limit)
    _, why = M.pull_rules(db, [fight.id], counts)
    scrubbed = M.scrubbed_mechanics(db, [fight.id])
    start = fight.start_time_ms or 0
    by_key = {m.key: m for m in M.BOSS_MECHANICS.get(fight.boss_name, [])}
    roles = {rid: p["role"] for rid, p in players.items()}

    # A pull lost to a wipe trigger that has a rule of its own: that rule counts the blamed players alone.
    trigger = next((t for t in M.WIPE_TRIGGERS.get(fight.boss_name, []) if t.key == fight.lost_to), None)
    blame_column = (trigger.mechanic if trigger and trigger.mechanic and lost and lost["kind"] == "trigger"
                    else None)
    blamed = ({rid for rid, in db.query(WipeBlame.raider_id).filter(WipeBlame.fight_id == fight.id)}
              if blame_column else set())

    rows = (db.query(MechanicEvent).filter(MechanicEvent.fight_id == fight.id)
            .order_by(MechanicEvent.time_ms, MechanicEvent.id).all())
    remaining = list(M.counted_events(db, [fight.id], limit=limit))
    events = [None] * len(rows)   # events[i]: the engine's counted event that rows[i] stands for, or None
    for i, r in enumerate(rows):   # first the very record (amount and detail too)
        e = next((e for e in remaining if (e.raider_id, e.mechanic, e.ability_id, e.time_ms, e.amount, e.detail)
                  == (r.raider_id, r.mechanic, r.ability_id, r.time_ms, r.amount, r.detail)), None)
        if e is not None:
            events[i], remaining = e, [x for x in remaining if x is not e]
    for i, r in enumerate(rows):   # then one whose detail the engine replaced (a wipe blame's cause)
        if events[i] is not None:
            continue
        e = next((e for e in remaining if (e.raider_id, e.mechanic, e.ability_id, e.time_ms)
                  == (r.raider_id, r.mechanic, r.ability_id, r.time_ms)), None)
        if e is not None:
            events[i], remaining = e, [x for x in remaining if x is not e]

    # Collision records ("collided with ...") that count: the raw rows of the same hit next to them go.
    collided: dict[tuple, list[int]] = {}
    for r, e in zip(rows, events):
        if e is not None and (r.detail or "").startswith("collided"):
            collided.setdefault((r.raider_id, r.mechanic), []).append(r.time_ms)

    after = f"After the pull was lost ({lost['text']})" if lost else "After the pull was lost"

    def left_out(r) -> str:
        """Which rule left the record out (the engine's own order of them, counted_events)."""
        m = by_key.get(r.mechanic)
        t = r.time_ms
        if (fight.id, r.mechanic) in scrubbed:
            return "Taken off this pull by hand"
        if blame_column == r.mechanic:
            if r.raider_id not in blamed:
                return "Counted only for the players blamed for losing the pull"
            if t < (fight.lost_at_ms or 0) - M.BLAME_BEFORE_MS:
                return "Too long before the loss to stand for the blame"
        if not counts(fight.id, r.raider_id, t):
            return after
        if blame_column != r.mechanic:
            w = why(fight.id, r.mechanic, r.ability_id, r.raider_id, t)
            if w == "soak":
                return "The planned soak, not a mistake"
            if w == "marked":
                if m and m.unless_marked and r.ability_id == m.unless_marked[0]:
                    return "Being marked isn't a mistake: a blast hitting someone unmarked counts"
                return "Marked for the bomb themself: their own blast"
            if w == "nowave":
                return f"Not {m.wave[1] / 1000:g} to {m.wave[2] / 1000:g} s after ability {m.wave[0]} landed on anyone"
            if w == "beside":
                aid = next(a for a, before, after in m.not_with if any(
                    o.raider_id == r.raider_id and o.ability_id == a and t - before <= o.time_ms <= t + after
                    for o in rows))
                return f"It came with the player's own hit by ability {aid}: that hit has its own column"
            if w == "first":
                n = next((n for aid, n in m.first_players if aid == r.ability_id), 0) if m else 0
                firsts: dict[int, int] = {}   # player -> their first hit that could count, as pull_rules sees them
                for other in rows:
                    if ((other.mechanic, other.ability_id) == (r.mechanic, r.ability_id)
                            and counts(fight.id, other.raider_id, other.time_ms)
                            and why(fight.id, other.mechanic, other.ability_id, other.raider_id,
                                    other.time_ms) != "soak"):
                        firsts.setdefault(other.raider_id, other.time_ms)
                if r.raider_id not in list(firsts)[:n]:
                    return f"Not among the first {n} players hit"
                return "Only the first hit of each of those players counts"
        if not (r.detail or "").startswith("collided") and any(
                c <= t <= c + M.COLLISION_WINDOW_MS for c in collided.get((r.raider_id, r.mechanic), ())):
            return "The same collision as the record that says who was in it"
        if m is None:
            return "No rule of this boss has this key any more"
        return "Left out by the rules"

    records = []
    for r, e in zip(rows, events):
        m = by_key.get(r.mechanic)
        role = roles.get(r.raider_id)
        rec = {"id": r.id, "stored": True, "time_ms": (r.time_ms or 0) - start,
               "raider_id": r.raider_id, "raider": players.get(r.raider_id, {}).get("name") or f"player {r.raider_id}",
               "role": role, "mechanic": r.mechanic, "label": m.label if m else r.mechanic,
               "ability_id": r.ability_id, "amount": r.amount, "detail": r.detail,
               "verdict": COUNTED, "reason": None, "note": None, "hit_at_ms": None, "blamed": False}
        if e is None or m is None:   # no rule of the boss has this key: no page can count it
            rec["verdict"], rec["reason"] = LEFT_OUT, left_out(r)
            records.append(rec)
            continue
        rec["blamed"] = e.blamed
        if e.blamed and (e.detail or "") != (r.detail or ""):
            rec["note"] = f"Shows the pull's cause: {e.detail}" if e.detail else None
        elif not M.tracked_on(m, fight.difficulty):
            rec["note"] = (f"A rule that isn't tracked on {difficulty_name(fight.difficulty)} pulls "
                           "(stored before the rule said so)")
        elif role in m.exclude_roles and not e.blamed:
            rec["note"] = f"Not counted for {ROLE_WORDS.get(role, 'this role')} in this pull"
        records.append(rec)
    for e in remaining:   # a wipe blame without a record of the player's own: one hit at the loss
        m = by_key.get(e.mechanic)
        records.append({"id": None, "stored": False, "time_ms": e.time_ms - start,
                        "raider_id": e.raider_id,
                        "raider": players.get(e.raider_id, {}).get("name") or f"player {e.raider_id}",
                        "role": roles.get(e.raider_id), "mechanic": e.mechanic,
                        "label": m.label if m else e.mechanic, "ability_id": e.ability_id, "amount": e.amount,
                        "detail": e.detail, "verdict": COUNTED,
                        "reason": "Stands for the wipe blame: no record of their own by the loss",
                        "note": None, "hit_at_ms": None, "blamed": True})

    records.sort(key=lambda rec: (rec["time_ms"], rec["mechanic"]))
    hits: dict[tuple, dict] = {}   # (raider, mechanic) -> the hit the chain is part of
    for rec in records:
        if rec["verdict"] != COUNTED:
            continue
        m = by_key.get(rec["mechanic"])
        gap = m.application_gap_ms if m else M.SAME_INSTANT_MS
        hit = hits.get((rec["raider_id"], rec["mechanic"]))
        if hit is not None and rec["time_ms"] - hit["last"] <= gap:
            rec["verdict"], rec["hit_at_ms"] = JOINED, hit["first"]
            rec["reason"] = (f"The same application of the debuff as the record at {clock(hit['first'])}" if gap
                             else f"The same instant as the record at {clock(hit['first'])}")
            hit["last"] = rec["time_ms"]
        else:
            hits[(rec["raider_id"], rec["mechanic"])] = {"first": rec["time_ms"], "last": rec["time_ms"]}
    return records


def stored_pull(db, fight_id: int, limit: int = DEFAULT_DEATH_LIMIT) -> Optional[dict]:
    """One imported pull as the tester shows it: the pull; when it counts as lost and why; the hits the
    Mechanics page counts in it, player by rule; its deaths; and every record the site holds of the boss's
    mechanics in it with the rule's verdict on each."""
    fight = db.get(Fight, fight_id)
    if fight is None:
        return None
    report = db.get(Report, fight.report_id)
    rules = rules_of(fight.boss_name)
    players = _players(db, fight)
    lost = _lost(db, fight, limit)
    counted = M.hits_in_pulls(db, [fight.id], fight.boss_name, limit, rules)
    return {"pull": _header(fight, report, len(players)), "lost": lost, "limit": limit,
            "mechanics": [mechanic_data(m) for m in rules],
            "players": sorted(players.values(), key=lambda p: p["name"]),
            "totals": _totals(counted, rules, players, fight.id),
            "deaths": _deaths(db, fight, rules, players, limit),
            "records": _records(db, fight, players, lost, limit)}


# --- Live: a pull read straight from Warcraft Logs ---

def _is_tracked_pull(fight: dict) -> bool:
    """What an import takes: a boss pull of a tracked difficulty (app/services/ingestion.py)."""
    return (fight.get("difficulty") in TRACKED and fight.get("kill") is not None
            and fight.get("name") not in M.IGNORED_BOSSES)


def _live_pull_summary(fight: dict) -> dict:
    start, end = fight.get("startTime") or 0, fight.get("endTime") or 0
    return {"id": None, "wcl_fight_id": fight["id"], "code": None, "title": None, "when": None,
            "boss": fight.get("name"), "difficulty": difficulty_name(fight.get("difficulty")),
            "difficulty_id": fight.get("difficulty"), "kill": bool(fight.get("kill")),
            "fight_pct": fight.get("fightPercentage"), "phase": fight.get("lastPhase"), "start_ms": start,
            "duration_ms": end - start, "size": len(fight.get("friendlyPlayers") or []), "imported": False,
            "records": None, "rules": len(M.BOSS_MECHANICS.get(fight.get("name") or "", []))}


def live_report(client, code: str) -> Optional[dict]:
    """A report straight from Warcraft Logs: its title, raid and the pulls an import would take."""
    report = client.fetch_report(code)["reportData"]["report"]
    if not report:
        return None
    return {"source": "warcraft logs", "code": code, "title": report.get("title"),
            "zone": (report.get("zone") or {}).get("name"), "when": _iso_ms(report.get("startTime")),
            "pulls": [_live_pull_summary(f) for f in report.get("fights") or [] if _is_tracked_pull(f)]}


def read_pull(client, code: str, fight_id: int) -> Optional[dict]:
    """A pull's events straight from Warcraft Logs: the damage the players took, the debuffs that landed on
    them and their deaths, with the report's actors and abilities. The abilities and one ability's records are
    cut from this. The two big reads are bounded by the pull's own times and read whole (WCLClient._whole_events).
    None: no such pull."""
    report = client.fetch_report(code)["reportData"]["report"] or {}
    fight = next((f for f in report.get("fights") or [] if f["id"] == fight_id), None)
    if fight is None:
        return None
    master = report.get("masterData") or {}
    actors = {a["id"]: a for a in master.get("actors") or []}
    abilities = {a["gameID"]: a for a in master.get("abilities") or []}
    start = fight.get("startTime") or 0

    def on_players(events, kind):
        out = []
        for e in events:
            if actors.get(e.get("targetID"), {}).get("type") != "Player":
                continue
            out.append({"t": e["timestamp"] - start, "kind": kind, "ability_id": e.get("abilityGameID"),
                        "source_id": e.get("sourceID"), "target_id": e.get("targetID"), "amount": e.get("amount"),
                        "tick": bool(e.get("tick")), "type": e.get("type")})
        return out

    summary = _live_pull_summary(fight)
    summary.update(code=code, title=report.get("title"), when=_iso_ms(report.get("startTime")))
    end = fight.get("endTime") or start
    events = (on_players(client.fetch_all_damage_taken(code, fight_id, start, end), "damage")
              + on_players(client.fetch_all_debuff_applications(code, fight_id, start, end), "debuff"))
    events.sort(key=lambda e: (e["t"], e["kind"]))
    data = {"pull": summary, "actors": actors, "abilities": abilities, "events": events,
            "deaths": sorted(on_players(client.fetch_all_deaths(code, [fight_id]), "death"), key=lambda e: e["t"])}
    return data


def _as_json(data: dict) -> str:
    return json.dumps(data, separators=(",", ":"))


def _from_json(payload: str) -> dict:
    """A kept read back from its JSON. The actors' ids and the abilities' game ids were the keys of
    dictionaries, which JSON writes as text: they are numbers again."""
    data = json.loads(payload)
    for key in ("actors", "abilities"):
        data[key] = {int(k): v for k, v in data[key].items()}
    return data


def _read_at(when: datetime) -> str:
    """A guild table keeps the moment as UTC without a zone: back with the zone, for the page's clock."""
    return when.replace(tzinfo=timezone.utc).isoformat()


def _kept(row: TesterPull) -> dict:
    return {**_from_json(row.data), "read_at": _read_at(row.read_at)}


def kept_pull(db, code: str, fight_id: int) -> Optional[dict]:
    """The pull's read as the site keeps it, with `read_at` (when Warcraft Logs was asked). None: none is
    kept."""
    row = db.query(TesterPull).filter_by(report_code=code, wcl_fight_id=fight_id).first()
    return _kept(row) if row is not None else None


def keep_pull(db, code: str, fight_id: int, data: dict) -> dict:
    """Keep a pull's read until an admin removes it from the page, in place of one kept before. → the kept
    read."""
    pull = data["pull"]
    row = db.query(TesterPull).filter_by(report_code=code, wcl_fight_id=fight_id).first()
    read_at = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    if row is None:
        row = TesterPull(report_code=code, wcl_fight_id=fight_id)
        db.add(row)
    row.boss = pull.get("boss")
    row.difficulty = pull.get("difficulty_id")
    row.events = len(data["events"])
    row.data, row.read_at = _as_json(data), read_at
    db.commit()
    return {**data, "read_at": _read_at(read_at)}


def remove_pull(db, code: str, fight_id: int) -> bool:
    """Take the kept read away. False: none was kept."""
    row = db.query(TesterPull).filter_by(report_code=code, wcl_fight_id=fight_id).first()
    if row is None:
        return False
    db.delete(row)
    db.commit()
    return True


def kept_reads(db) -> list[dict]:
    """Every kept read of the guild, newest first: the page's list of what is kept and can be removed."""
    rows = db.query(TesterPull).order_by(TesterPull.read_at.desc(), TesterPull.id.desc()).all()
    return [{"report_code": r.report_code, "wcl_fight_id": r.wcl_fight_id, "boss": r.boss,
             "difficulty": None if r.difficulty is None else difficulty_name(r.difficulty),
             "events": r.events, "read_at": _read_at(r.read_at)} for r in rows]


def _actor_kind(actor: dict) -> str:
    if actor.get("type") == "Player":
        return "player"
    if actor.get("subType") == "Boss":
        return "boss"
    return "npc" if actor.get("type") == "NPC" else "unknown"


def _ability_name(data: dict, kind: str, ability_id) -> str:
    return (data["abilities"].get(ability_id) or {}).get("name") or f"Ability {ability_id}"


def live_abilities(data: dict) -> list[dict]:
    """What hit the players in the pull, per ability: damage or debuff, how much, how many times, on how
    many players, cast by whom, and whether a rule of the site tracks it on this boss. Cast by the boss
    first, tracked ones first."""
    pull = data["pull"]
    actors = data["actors"]
    groups: dict[tuple, dict] = {}
    for e in data["events"]:
        g = groups.setdefault((e["kind"], e["ability_id"]),
                              {"events": 0, "amount": 0, "ticks": 0, "players": set(), "sources": {}})
        g["events"] += 1
        g["amount"] += e["amount"] or 0
        g["ticks"] += 1 if e["tick"] else 0
        g["players"].add(e["target_id"])
        g["sources"][e["source_id"]] = g["sources"].get(e["source_id"], 0) + 1
    out = []
    for (kind, aid), g in groups.items():
        m = M.mechanic_for(pull["boss"], kind, aid, pull.get("difficulty_id"))
        cast_by = sorted(({"id": sid, "name": actors.get(sid, {}).get("name") or f"actor {sid}",
                           "kind": _actor_kind(actors.get(sid, {})), "events": n,
                           "game_id": actors.get(sid, {}).get("gameID")} for sid, n in g["sources"].items()),
                         key=lambda c: (-c["events"], c["name"]))
        kinds = {c["kind"] for c in cast_by}
        out.append({"kind": kind, "ability_id": aid, "name": _ability_name(data, kind, aid),
                    "events": g["events"], "amount": g["amount"], "ticks": g["ticks"], "players": len(g["players"]),
                    "cast_by": cast_by[:4], "cast_by_more": max(0, len(cast_by) - 4),
                    "cast_kind": kinds.pop() if len(kinds) == 1 else "mixed",
                    "tracked": {"key": m.key, "label": m.label, "note": m.note} if m else None})
    out.sort(key=lambda a: (a["tracked"] is None, a["cast_kind"] != "boss",
                            -a["amount"] if a["kind"] == "damage" else -a["events"]))
    return out


def live_records(data: dict, kind: str, ability_id: int, limit: int = DEFAULT_DEATH_LIMIT) -> dict:
    """One ability's records in a pull read from Warcraft Logs, each with what the site's counting does with
    it: records of the same instant are one hit (a rule's application gap joins longer), nothing after the
    pull's limit-th death counts, and a rule adds its own (only the ticks, or not the ticks). The roles
    played and the wipe triggers are known only to an imported pull, so they aren't judged here."""
    pull = data["pull"]
    actors = data["actors"]
    m = M.mechanic_for(pull["boss"], kind, ability_id, pull.get("difficulty_id"))
    events = [e for e in data["events"] if e["kind"] == kind and e["ability_id"] == ability_id]
    deaths = data["deaths"]
    lost = deaths[limit - 1]["t"] if len(deaths) >= limit else None
    gap = m.application_gap_ms if m else M.SAME_INSTANT_MS
    records = []
    last: dict[int, dict] = {}   # player -> the hit their chain is part of
    for e in events:
        rec = {"time_ms": e["t"], "player_id": e["target_id"], "player": actors[e["target_id"]].get("name"),
               "class": actors[e["target_id"]].get("subType"), "amount": e["amount"], "tick": e["tick"],
               "type": e["type"], "source_id": e["source_id"],
               "source": (actors.get(e["source_id"]) or {}).get("name") or f"actor {e['source_id']}",
               "verdict": COUNTED, "reason": None, "hit_at_ms": None}
        if m and m.ticks_only and not e["tick"]:
            rec["verdict"], rec["reason"] = LEFT_OUT, "Only the ticks count for this rule"
        elif m and m.skip_ticks and e["tick"]:
            rec["verdict"], rec["reason"] = LEFT_OUT, "The hit counts, not the ticks that follow it"
        elif lost is not None and e["t"] > lost:
            rec["verdict"], rec["reason"] = LEFT_OUT, f"After the pull was lost (its {ordinal(limit)} death)"
        records.append(rec)
    soaks = bool(m and any(aid == ability_id for aid in m.soak[1])) if m and m.soak else False
    first_n = next((n for aid, n in m.first_players if aid == ability_id), None) if m else None
    if first_n is not None:   # the rule's first players (pull_rules): the first n hit count, their first hit alone
        firsts: dict[int, int] = {}
        for rec in records:
            if rec["verdict"] == COUNTED:
                firsts.setdefault(rec["player_id"], rec["time_ms"])
        for rec in records:
            if rec["verdict"] != COUNTED:
                continue
            if rec["player_id"] not in list(firsts)[:first_n]:
                rec["verdict"], rec["reason"] = LEFT_OUT, f"Not among the first {first_n} players hit"
            elif rec["time_ms"] > firsts[rec["player_id"]]:
                rec["verdict"], rec["reason"] = LEFT_OUT, "Only the first hit of each of those players counts"
    for rec in records:
        if rec["verdict"] != COUNTED:
            continue
        e = rec
        hit = last.get(e["player_id"])
        if hit is not None and e["time_ms"] - hit["last"] <= gap:
            rec["verdict"], rec["hit_at_ms"] = JOINED, hit["first"]
            rec["reason"] = (f"The same application of the debuff as the record at {clock(hit['first'])}" if gap
                             else f"The same instant as the record at {clock(hit['first'])}")
            hit["last"] = e["time_ms"]
        else:
            last[e["player_id"]] = {"first": e["time_ms"], "last": e["time_ms"]}
    hits: dict[int, int] = {}
    for rec in records:
        if rec["verdict"] == COUNTED:
            hits[rec["player_id"]] = hits.get(rec["player_id"], 0) + 1
    per_player = sorted(({"player_id": pid, "player": actors[pid].get("name"), "hits": n} for pid, n in hits.items()),
                        key=lambda row: (-row["hits"], row["player"]))
    own = bool(m and (m.unless_marked or m.after_marked or m.wave or m.not_with))
    not_judged = (["the roles played", "the wipe triggers"] + (["soaks"] if soaks else [])
                  + (["the rule's own conditions (marks, the wave, hits beside it)"] if own else []))
    return {"ability": {"kind": kind, "ability_id": ability_id, "name": _ability_name(data, kind, ability_id)},
            "tracked": mechanic_data(m) if m else None,
            "lost": {"time_ms": lost, "text": f"its {ordinal(limit)} death"} if lost is not None else None,
            "records": records, "hits": per_player,
            "hits_total": sum(hits.values()),
            "note": ("Read straight from Warcraft Logs, one ability at a time, with the limit-th death taken "
                     f"from its death events; {', '.join(not_judged)} are judged on imported pulls only.")}
