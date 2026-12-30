"""The rule tester (app/services/rule_tester.py, app/routers/rule_tester.py): addresses, an imported pull
with the rule's verdict on every record the site holds of it, a pull read straight from Warcraft Logs, and
the page's answers."""
import re
import time
from datetime import datetime, timezone
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app import mechanics as M
from app.models import Death, Fight, FightPlayer, MechanicEvent, Raider, Report, ScrubbedMechanic, Tier, WipeBlame
from app.services import rule_tester as T

CODE = "1W7NrTznVb2CF9Dm"
START = 1_000_000            # the pull starts this far into the report
HEROIC, MYTHIC = 4, 5

RULES = {"Gnarlroot": [
    M.Mechanic("slam", "Slam", "hit by the slam", (("damage", 111),)),
    M.Mechanic("mark", "Mark", "", (("debuff", 222),)),
    M.Mechanic("burst", "Burst", "one per application", (("damage", 333),), application_gap_ms=2000),
    M.Mechanic("ticks", "Burst ticks", "", (("damage", 444),), ticks_only=True),
    M.Mechanic("first-hit", "First Hit", "", (("damage", 555),), first_players=((555, 1),)),
    M.Mechanic("died-to-slam", "Died to Slam", "", (("death", 111),)),
    M.Mechanic("mythic-only", "Mythic Slam", "", (("damage", 777),), difficulties=(MYTHIC,)),
]}
COLUMNS = ["slam", "mark", "burst", "ticks", "first-hit", "died-to-slam", "mythic-only"]   # the boss's rules: the Mechanics page's columns
LAIR = {"Viperlair": [
    M.Mechanic("egg", "Egg hatched", "", (("damage", 888),)),
    M.Mechanic("slam", "Slam", "", (("damage", 111),)),
    M.Mechanic("wave", "Wave", "", (("damage", 444),)),
]}
TRIGGERS = {"Viperlair": [M.WipeTrigger("viper", "Viper spawned", 100, (), mechanic="egg")]}


def at(seconds):
    return START + round(seconds * 1000)


def _ev(fight, raider, mechanic, ability_id, seconds, amount=None, detail=None):
    return MechanicEvent(fight_id=fight.id, raider_id=raider.id, mechanic=mechanic, ability_id=ability_id,
                         time_ms=at(seconds), amount=amount, detail=detail)


def _night(db, boss="Gnarlroot", **fight):
    """An imported Thursday with one Heroic pull: Dan dies at 0:30, Carol at 1:00 (the pull is lost there)."""
    tier = Tier(name="Zone", wcl_zone_id=1, is_current=True)
    db.add(tier)
    db.flush()
    rep = Report(wcl_code=CODE, tier_id=tier.id, title="Thursday", report_date=datetime(2026, 12, 18),
                 ingested_at=datetime.utcnow())
    db.add(rep)
    db.flush()
    pull = Fight(report_id=rep.id, wcl_fight_id=3, pull_number=3, boss_name=boss, difficulty=HEROIC,
                 start_time_ms=START, end_time_ms=at(90), duration_ms=90_000, **fight)
    db.add(pull)
    raiders = [Raider(name=name, role=role) for name, role in
               (("Alice", "dps"), ("Bob", "tank"), ("Carol", "healer"), ("Dan", "dps"))]
    db.add_all(raiders)
    db.flush()
    db.add_all([FightPlayer(fight_id=pull.id, raider_id=r.id, role=r.role) for r in raiders])
    who = {r.name: r for r in raiders}
    db.add_all([Death(fight_id=pull.id, raider_id=who["Dan"].id, report_code=CODE, death_order=1, time_ms=at(30),
                      ability_id=111, ability_name="Slam"),
                Death(fight_id=pull.id, raider_id=who["Carol"].id, report_code=CODE, death_order=2, time_ms=at(60),
                      ability_id=999, ability_name="Falling")])
    db.commit()
    return rep, pull, who


class FakeWarcraftLogs:
    """The client's answers for one report (the shapes of app/services/wcl.py)."""

    def __init__(self):
        self.reads = []
        s = 60_000      # fight 1 starts a minute into the report
        self.report = {"reportData": {"report": {
            "title": "Mythic night", "startTime": 1_700_000_000_000, "zone": {"name": "Zone"},
            "fights": [
                {"id": 1, "name": "Gnarlroot", "kill": False, "startTime": s, "endTime": s + 90_000, "difficulty": 5,
                 "friendlyPlayers": [1, 2], "fightPercentage": 12.5, "lastPhase": 2},
                {"id": 2, "name": "Gnarlroot", "kill": True, "startTime": 200_000, "endTime": 240_000,
                 "difficulty": 4, "friendlyPlayers": [1, 2]},
                {"id": 3, "name": "Trash mob", "kill": None, "startTime": 0, "endTime": 900, "difficulty": 5,
                 "friendlyPlayers": [1]},
                {"id": 4, "name": "Nymrissa Wavecaller", "kill": True, "startTime": 300_000, "endTime": 330_000,
                 "difficulty": 5, "friendlyPlayers": [1, 2]},      # an ignored boss
            ],
            "masterData": {
                "actors": [{"id": 1, "name": "Alice", "type": "Player", "subType": "Druid"},
                           {"id": 2, "name": "Bob", "type": "Player", "subType": "Warrior"},
                           {"id": 10, "name": "Gnarlroot", "type": "NPC", "subType": "Boss"},
                           {"id": 11, "name": "Egg", "type": "NPC", "subType": "NPC"}],
                "abilities": [{"gameID": 111, "name": "Slam"}, {"gameID": 444, "name": "Tick"},
                              {"gameID": 999, "name": "Heal pot"}, {"gameID": 222, "name": "Mark"},
                              {"gameID": 555, "name": "First"}],
            },
        }}}

        def ev(t, target, source, aid, amount=0, tick=False, kind="damage"):
            return {"fight": 1, "timestamp": s + t, "targetID": target, "sourceID": source, "abilityGameID": aid,
                    "amount": amount, "tick": tick, "type": kind}

        self.damage = [
            ev(10_000, 1, 10, 111, 100), ev(10_000, 1, 10, 111, 100), ev(20_000, 1, 10, 111, 200),
            ev(75_000, 1, 10, 111, 100),                       # after the 2nd death
            ev(5_000, 1, 11, 444, 70), ev(6_000, 1, 11, 444, 70, tick=True), ev(7_000, 2, 10, 444, 30, tick=True),
            ev(3_000, 2, 10, 555, 300), ev(3_500, 1, 10, 555, 50), ev(4_000, 2, 10, 555, 10),
            ev(8_000, 1, 1, 999, 0),
            ev(2_000, 10, 1, 111, 5),                          # the boss's own damage: not a player
        ]
        self.debuffs = [ev(15_000, 1, 10, 222, kind="applydebuff"), ev(15_300, 1, 10, 222, kind="applydebuff"),
                        ev(16_000, 10, 1, 222, kind="removedebuff")]
        self.deaths = [ev(40_000, 2, 10, 888, kind="death"), ev(70_000, 1, 10, 888, kind="death")]

    def fetch_report(self, code):
        self.reads.append("report")
        return self.report

    def fetch_all_damage_taken(self, code, fight_ids):
        self.reads.append("damage")
        return self.damage

    def fetch_all_debuff_applications(self, code, fight_ids):
        self.reads.append("debuffs")
        return self.debuffs

    def fetch_all_deaths(self, code, fight_ids):
        self.reads.append("deaths")
        return self.deaths


# --- Addresses ---

def test_addresses_and_words():
    link = f"https://www.warcraftlogs.com/reports/{CODE}#fight=3&source=damagetaken"
    assert T.report_code(link) == CODE
    assert T.report_code(f"warcraftlogs.com/reports/{CODE}") == CODE
    assert T.report_code(CODE) == CODE
    assert T.report_code(f"https://www.warcraftlogs.com/reports/{CODE}x") is None      # 17 characters
    assert T.report_code(f"x{CODE}") is None                                            # glued to a word
    assert T.report_code("https://www.warcraftlogs.com/guild/id/584911") is None
    assert T.report_code("") is None and T.report_code(None) is None
    assert T.fight_in_link(link) == 3
    assert T.fight_in_link(f"https://www.warcraftlogs.com/reports/{CODE}?fight=12") == 12
    assert T.fight_in_link(f"https://www.warcraftlogs.com/reports/{CODE}#source=damage") is None
    assert [T.ordinal(n) for n in (1, 2, 3, 4, 11, 12, 13, 21, 22, 101)] == [
        "1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "22nd", "101st"]
    assert (T.difficulty_name(HEROIC), T.difficulty_name(MYTHIC), T.difficulty_name(3),
            T.difficulty_name(1), T.difficulty_name(None)) == ("Heroic", "Mythic", "Normal", "Not tracked",
                                                                "Not tracked")
    assert (T.clock(0), T.clock(9_999), T.clock(61_000), T.clock(600_000)) == ("0:00", "0:09", "1:01", "10:00")


# --- An imported pull ---

def test_stored_pull_gives_every_record_its_verdict(db):
    rep, pull, who = _night(db)
    db.add_all([
        _ev(pull, who["Alice"], "slam", 111, 10, 100),
        _ev(pull, who["Alice"], "slam", 111, 10, 100),             # the same instant: one hit
        _ev(pull, who["Alice"], "slam", 111, 20, 200),
        _ev(pull, who["Bob"], "slam", 111, 12, 100),               # the tank: an event, not a hit in their row
        _ev(pull, who["Alice"], "slam", 111, 70, 100),             # after the 2nd death
        _ev(pull, who["Alice"], "mark", 222, 15, detail="collided with Bob"),
        _ev(pull, who["Alice"], "mark", 222, 15.3),                # the raw record of that collision
        _ev(pull, who["Alice"], "burst", 333, 5, 50), _ev(pull, who["Alice"], "burst", 333, 6, 50),
        _ev(pull, who["Alice"], "burst", 333, 8, 50), _ev(pull, who["Alice"], "burst", 333, 12, 50),
        _ev(pull, who["Dan"], "first-hit", 555, 3, 300),
        _ev(pull, who["Alice"], "first-hit", 555, 3.5),            # not among the first players hit
        _ev(pull, who["Dan"], "first-hit", 555, 4),                # their later hit
        _ev(pull, who["Alice"], "gone-rule", 123, 8),              # no rule has this key any more
        _ev(pull, who["Alice"], "mythic-only", 777, 9, 10),        # stored on a Heroic pull all the same
    ])
    db.commit()

    with patch("app.mechanics.BOSS_MECHANICS", RULES):
        answer = T.stored_pull(db, pull.id, limit=2)

    head = answer["pull"]
    assert (head["boss"], head["difficulty"], head["kill"], head["duration_ms"], head["size"], head["code"],
            head["wcl_fight_id"], head["imported"]) == ("Gnarlroot", "Heroic", False, 90_000, 4, CODE, 3, True)
    assert answer["lost"] == {"time_ms": 60_000, "kind": "death", "text": "its 2nd death"}

    verdicts = sorted((r["raider"], r["mechanic"], r["time_ms"], r["verdict"]) for r in answer["records"])
    assert verdicts == sorted([
        ("Alice", "slam", 10_000, "counted"), ("Alice", "slam", 10_000, "joined"),
        ("Alice", "slam", 20_000, "counted"),
        ("Bob", "slam", 12_000, "counted"),
        ("Alice", "slam", 70_000, "left out"),
        ("Alice", "mark", 15_000, "counted"), ("Alice", "mark", 15_300, "left out"),
        ("Alice", "burst", 5_000, "counted"), ("Alice", "burst", 6_000, "joined"),
        ("Alice", "burst", 8_000, "joined"), ("Alice", "burst", 12_000, "counted"),
        ("Dan", "first-hit", 3_000, "counted"), ("Alice", "first-hit", 3_500, "left out"),
        ("Dan", "first-hit", 4_000, "left out"),
        ("Alice", "gone-rule", 8_000, "left out"),
        ("Alice", "mythic-only", 9_000, "counted"),
    ])
    left_out = {(r["raider"], r["mechanic"], r["time_ms"]): r["reason"] for r in answer["records"]
                if r["verdict"] == "left out"}
    assert left_out == {
        ("Alice", "slam", 70_000): "After the pull was lost (its 2nd death)",
        ("Alice", "mark", 15_300): "The same collision as the record that says who was in it",
        ("Alice", "first-hit", 3_500): "Not among the first 1 players hit",
        ("Dan", "first-hit", 4_000): "Only the first hit of each of those players counts",
        ("Alice", "gone-rule", 8_000): "No rule of this boss has this key any more",
    }
    joined = {(r["mechanic"], r["time_ms"]): (r["hit_at_ms"], r["reason"]) for r in answer["records"]
              if r["verdict"] == "joined"}
    assert joined == {
        ("slam", 10_000): (10_000, "The same instant as the record at 0:10"),
        ("burst", 6_000): (5_000, "The same application of the debuff as the record at 0:05"),
        ("burst", 8_000): (5_000, "The same application of the debuff as the record at 0:05"),
    }
    notes = {(r["raider"], r["mechanic"], r["time_ms"]): r["note"] for r in answer["records"] if r["note"]}
    assert notes == {
        ("Bob", "slam", 12_000): "Not counted for tanks in this pull",
        ("Alice", "mythic-only", 9_000): "A rule that isn't tracked on Heroic pulls (stored before the rule "
                                         "said so)",
    }
    assert all(r["stored"] and r["id"] for r in answer["records"])

    # The hits the Mechanics page counts in this pull (hits_in_pulls), per player.
    assert [r["raider"] for r in answer["totals"]] == ["Alice", "Dan", "Bob", "Carol"]
    rows = {r["raider"]: r for r in answer["totals"]}
    # ...as the Mechanics page lists them: every rule of the boss is a column, whatever the pull's difficulty.
    assert rows["Alice"]["hits"] == {"slam": 2, "mark": 1, "burst": 2, "ticks": 0, "first-hit": 0,
                                     "died-to-slam": 0, "mythic-only": 1}
    assert (rows["Alice"]["total"], rows["Alice"]["damage"], rows["Alice"]["role"]) == (6, 610, "dps")
    assert rows["Dan"]["hits"] == {"slam": 0, "mark": 0, "burst": 0, "ticks": 0, "first-hit": 1,
                                   "died-to-slam": 1, "mythic-only": 0}
    assert (rows["Dan"]["total"], rows["Dan"]["damage"]) == (2, 300)
    assert rows["Bob"]["hits"] == dict.fromkeys(COLUMNS)              # the tank: every column blank
    assert (rows["Bob"]["total"], rows["Bob"]["role"]) == (0, "tank")
    assert rows["Carol"]["total"] == 0
    assert [m["key"] for m in answer["mechanics"]] == COLUMNS
    assert answer["mechanics"][2] == {
        "key": "burst", "label": "Burst", "note": "one per application", "sources": [["damage", 333]],
        "excludes": ["tank"], "application_gap_ms": 2000, "ticks_only": False, "skip_ticks": False,
        "carrier_debuff": 0, "first_players": [], "soak": None, "same_as": [], "difficulties": [],
        "unless_marked": [], "after_marked": []}

    assert [(d["raider"], d["time_ms"], d["counts"], d["counted_as"], d["mechanic"]) for d in answer["deaths"]] == [
        ("Dan", 30_000, True, True, "Died to Slam"), ("Carol", 60_000, True, False, None)]
    assert [p["name"] for p in answer["players"]] == ["Alice", "Bob", "Carol", "Dan"]
    assert T.stored_pull(db, 9999) is None


def test_stored_pull_says_why_on_a_pull_lost_to_a_wipe_trigger(db):
    """The rule of the wipe trigger counts the blamed players alone; a rule taken off the pull by hand
    counts for nobody."""
    rep, pull, who = _night(db, boss="Viperlair", lost_at_ms=at(40), lost_to="viper", lost_cause="caustic",
                            lost_from_deaths=1)
    db.add_all([
        _ev(pull, who["Dan"], "egg", 888, 39.8, 900, "hit by Caustic Waves"),   # the blamed player's own record
        _ev(pull, who["Alice"], "egg", 888, 39.9, 900),                         # splashed next to it
        _ev(pull, who["Dan"], "egg", 888, 30, 900),                             # too long before the loss
        _ev(pull, who["Alice"], "slam", 111, 45, 100),                          # after the loss
        _ev(pull, who["Alice"], "slam", 111, 20, 100),
        _ev(pull, who["Bob"], "wave", 444, 25, 100),
        WipeBlame(fight_id=pull.id, raider_id=who["Dan"].id),
        WipeBlame(fight_id=pull.id, raider_id=who["Carol"].id, manual=True, note="VOD"),   # no record of her own
        ScrubbedMechanic(report_code=CODE, wcl_fight_id=3, mechanic="wave"),
    ])
    db.commit()

    with patch("app.mechanics.BOSS_MECHANICS", LAIR), patch("app.mechanics.WIPE_TRIGGERS", TRIGGERS):
        answer = T.stored_pull(db, pull.id, limit=2)

    assert answer["lost"] == {"time_ms": 40_000, "kind": "trigger", "text": "Viper spawned",
                              "cause": "caustic"}
    recs = {(r["raider"], r["mechanic"], r["time_ms"]): r for r in answer["records"]}
    assert (recs[("Dan", "egg", 39_800)]["verdict"], recs[("Dan", "egg", 39_800)]["blamed"]) == ("counted", True)
    assert recs[("Alice", "egg", 39_900)]["reason"] == "Counted only for the players blamed for losing the pull"
    assert recs[("Dan", "egg", 30_000)]["reason"] == "Too long before the loss to stand for the blame"
    assert recs[("Alice", "slam", 45_000)]["reason"] == "After the pull was lost (Viper spawned)"
    assert recs[("Alice", "slam", 20_000)]["verdict"] == "counted"
    assert recs[("Bob", "wave", 25_000)]["reason"] == "Taken off this pull by hand"
    carol = recs[("Carol", "egg", 40_000)]
    assert (carol["stored"], carol["verdict"], carol["blamed"], carol["label"]) == (False, "counted", True,
                                                                                    "Egg hatched")
    assert carol["reason"] == "Stands for the wipe blame: no record of their own by the loss"
    assert (carol["detail"], carol["note"]) == ("blamed by hand: VOD", None)
    assert {r["raider"]: r["hits"]["egg"] for r in answer["totals"]} == {
        "Dan": 1, "Carol": 1, "Alice": 0, "Bob": None}


def test_gloombomb_counts_the_bystanders_and_the_marked_who_died(db):
    """Owner (2026-12-31): a player not marked who got Gravebound stood in the blast; a marked player who
    died from it is blamed too, in a column of its own. The marked player's own Gravebound, the mark itself
    and the tank's Gravebound (Soul Sever) never count."""
    gloom = [m for m in M.BOSS_MECHANICS["The Coiled Altar"] if m.key.startswith("gloombomb")]
    rep, pull, who = _night(db)
    db.query(Death).delete()
    db.add_all([
        _ev(pull, who["Alice"], "gloombomb-aoe", 1310881, 10),     # marked...
        _ev(pull, who["Carol"], "gloombomb-aoe", 1310881, 10),
        _ev(pull, who["Alice"], "gloombomb-aoe", 1286837, 15),     # ...and Gravebound 5 s later: their own
        _ev(pull, who["Carol"], "gloombomb-aoe", 1286837, 15),
        _ev(pull, who["Dan"], "gloombomb-aoe", 1286837, 15),       # not marked: stood in the blast
        _ev(pull, who["Bob"], "gloombomb-aoe", 1286837, 15),       # the tank's (Soul Sever)
        Death(fight_id=pull.id, raider_id=who["Carol"].id, report_code=CODE, death_order=1, time_ms=at(17),
              ability_id=1310883, ability_name="Gloombomb"),       # marked, then died from it (a healer)
        Death(fight_id=pull.id, raider_id=who["Dan"].id, report_code=CODE, death_order=2, time_ms=at(40),
              ability_id=1310883, ability_name="Gloombomb"),       # died from it unmarked: not that rule's
    ])
    db.commit()

    with patch("app.mechanics.BOSS_MECHANICS", {"Gnarlroot": gloom}):
        counted = M.hits_in_pulls(db, [pull.id], "Gnarlroot", 2, gloom)
        answer = T.stored_pull(db, pull.id, 2)

    assert counted["hits"] == {(who["Dan"].id, "gloombomb-aoe"): 1, (who["Carol"].id, "gloombomb-death"): 1}
    seen = {(r["raider"], r["ability_id"]): r for r in answer["records"]}
    assert (seen["Alice", 1310881]["verdict"], seen["Alice", 1310881]["reason"]) == (
        "left out", "Being marked isn't a mistake: a blast hitting someone unmarked counts")
    assert (seen["Alice", 1286837]["verdict"], seen["Alice", 1286837]["reason"]) == (
        "left out", "Marked for the bomb themself: their own blast")
    assert (seen["Dan", 1286837]["verdict"], seen["Dan", 1286837]["reason"]) == ("counted", None)
    assert seen["Bob", 1286837]["note"] == "Not counted for tanks in this pull"
    deaths = {d["raider"]: d for d in answer["deaths"]}
    assert (deaths["Carol"]["mechanic"], deaths["Carol"]["counted_as"]) == ("Gloombomb (death)", True)
    assert (deaths["Dan"]["mechanic"], deaths["Dan"]["counted_as"]) == (None, False)


def test_stored_report_lists_its_pulls(db):
    rep, pull, who = _night(db)
    db.add_all([Fight(report_id=rep.id, wcl_fight_id=1, boss_name="Gnarlroot", difficulty=MYTHIC, is_kill=True,
                      start_time_ms=0, end_time_ms=10_000, fight_pct=100.0),
                Fight(report_id=rep.id, wcl_fight_id=2, boss_name="Other boss", difficulty=3, is_kill=False,
                      start_time_ms=500_000),
                _ev(pull, who["Alice"], "slam", 111, 10, 100)])
    db.commit()

    with patch("app.mechanics.BOSS_MECHANICS", RULES):
        answer = T.stored_report(db, rep)

    assert (answer["source"], answer["code"], answer["title"], answer["when"]) == (
        "imported", CODE, "Thursday", "2026-12-18T00:00:00")
    assert [(p["wcl_fight_id"], p["boss"], p["difficulty"], p["kill"], p["size"], p["records"], p["rules"],
             p["imported"]) for p in answer["pulls"]] == [
        (1, "Gnarlroot", "Mythic", True, 0, 0, 7, True),
        (2, "Other boss", "Normal", False, 0, 0, 0, True),
        (3, "Gnarlroot", "Heroic", False, 4, 1, 7, True)]
    assert answer["pulls"][2]["id"] == pull.id


# --- A pull read straight from Warcraft Logs ---

def test_live_report_and_pull_read_what_an_import_would_take():
    wcl = FakeWarcraftLogs()
    with patch("app.mechanics.BOSS_MECHANICS", RULES):
        report = T.live_report(wcl, CODE)
        data = T.read_pull(wcl, CODE, 1)
        abilities = T.live_abilities(data)

    assert (report["source"], report["code"], report["title"], report["zone"], report["when"]) == (
        "warcraft logs", CODE, "Mythic night", "Zone", "2023-11-14T22:13:20+00:00")
    assert [(p["wcl_fight_id"], p["difficulty"], p["kill"]) for p in report["pulls"]] == [
        (1, "Mythic", False), (2, "Heroic", True)]
    first = report["pulls"][0]
    assert (first["size"], first["duration_ms"], first["fight_pct"], first["phase"], first["imported"],
            first["boss"]) == (2, 90_000, 12.5, 2, False, "Gnarlroot")
    assert (first["rules"], first["records"]) == (7, None)   # the site's rules of the boss, imported or not

    assert wcl.reads == ["report", "report", "damage", "debuffs", "deaths"]   # the list read the report too
    assert (data["pull"]["imported"], data["pull"]["code"], data["pull"]["title"]) == (False, CODE, "Mythic night")
    assert len(data["events"]) == 11 + 2        # on the players only: the boss's own row is left out
    assert [(e["t"], e["kind"], e["ability_id"]) for e in data["deaths"]] == [(40_000, "death", 888),
                                                                              (70_000, "death", 888)]
    slam = next(e for e in data["events"] if e["ability_id"] == 111)
    assert slam == {"t": 10_000, "kind": "damage", "ability_id": 111, "source_id": 10, "target_id": 1,
                    "amount": 100, "tick": False, "type": "damage"}
    assert all(e["target_id"] in (1, 2) for e in data["events"])
    assert len(wcl.reads) == 5
    assert T.read_pull(wcl, CODE, 99) is None      # no such pull: Warcraft Logs is asked, and nothing is cut

    # What hit the players: tracked rules first, then what the boss casts alone, mixed sources, the rest.
    assert [(a["kind"], a["ability_id"]) for a in abilities] == [
        ("damage", 111), ("damage", 555), ("debuff", 222), ("damage", 444), ("damage", 999)]
    by_key = {(a["kind"], a["ability_id"]): a for a in abilities}
    assert by_key[("damage", 111)] == {
        "kind": "damage", "ability_id": 111, "name": "Slam", "events": 4, "amount": 500, "ticks": 0,
        "players": 1, "cast_by": [{"id": 10, "name": "Gnarlroot", "kind": "boss", "events": 4, "game_id": None}],
        "cast_by_more": 0, "cast_kind": "boss", "tracked": {"key": "slam", "label": "Slam",
                                                            "note": "hit by the slam"}}
    tick = by_key[("damage", 444)]
    assert (tick["name"], tick["events"], tick["amount"], tick["ticks"], tick["players"], tick["cast_kind"],
            tick["tracked"]["key"]) == ("Tick", 3, 170, 2, 2, "mixed", "ticks")
    assert tick["cast_by"] == [{"id": 11, "name": "Egg", "kind": "npc", "events": 2, "game_id": None},
                               {"id": 10, "name": "Gnarlroot", "kind": "boss", "events": 1, "game_id": None}]
    assert (by_key[("damage", 555)]["players"], by_key[("damage", 555)]["cast_kind"]) == (2, "boss")
    pot = by_key[("damage", 999)]
    assert (pot["name"], pot["tracked"], pot["cast_kind"], pot["cast_by"][0]["name"]) == ("Heal pot", None,
                                                                                         "player", "Alice")


def test_live_records_say_what_the_counting_does_with_each():
    wcl = FakeWarcraftLogs()
    with patch("app.mechanics.BOSS_MECHANICS", RULES):
        data = T.read_pull(wcl, CODE, 1)
        slam = T.live_records(data, "damage", 111, limit=2)
        tick = T.live_records(data, "damage", 444, limit=2)
        first = T.live_records(data, "damage", 555, limit=2)
        pot = T.live_records(data, "damage", 999, limit=2)
        mark = T.live_records(data, "debuff", 222, limit=2)
        late = T.live_records(data, "damage", 111, limit=1)

    assert (slam["ability"]["name"], slam["tracked"]["key"], slam["hits"], slam["hits_total"]) == (
        "Slam", "slam", [{"player_id": 1, "player": "Alice", "hits": 2}], 2)
    assert slam["lost"] == {"time_ms": 70_000, "text": "its 2nd death"}
    assert [(r["time_ms"], r["verdict"], r["hit_at_ms"], r["reason"]) for r in slam["records"]] == [
        (10_000, "counted", None, None),
        (10_000, "joined", 10_000, "The same instant as the record at 0:10"),
        (20_000, "counted", None, None),
        (75_000, "left out", None, "After the pull was lost (its 2nd death)")]
    assert slam["records"][0] | {"time_ms": 0} == {
        "time_ms": 0, "player_id": 1, "player": "Alice", "class": "Druid", "amount": 100, "tick": False,
        "type": "damage", "source_id": 10, "source": "Gnarlroot", "verdict": "counted", "reason": None,
        "hit_at_ms": None}
    assert "imported pulls only" in slam["note"]

    assert [(r["tick"], r["verdict"], r["reason"]) for r in tick["records"]] == [
        (False, "left out", "Only the ticks count for this rule"), (True, "counted", None), (True, "counted", None)]
    assert (tick["hits_total"], tick["hits"]) == (2, [                  # equal hits: by name
        {"player_id": 1, "player": "Alice", "hits": 1}, {"player_id": 2, "player": "Bob", "hits": 1}])

    assert [(r["player"], r["time_ms"], r["verdict"], r["reason"]) for r in first["records"]] == [
        ("Bob", 3_000, "counted", None),
        ("Alice", 3_500, "left out", "Not among the first 1 players hit"),
        ("Bob", 4_000, "left out", "Only the first hit of each of those players counts")]
    assert first["hits"] == [{"player_id": 2, "player": "Bob", "hits": 1}]

    assert (pot["tracked"], pot["hits_total"], pot["hits"][0]["player"]) == (None, 1, "Alice")
    assert [(r["verdict"]) for r in mark["records"]] == ["counted", "counted"]      # 0.3 s apart: two hits
    assert mark["hits_total"] == 2
    assert late["lost"]["text"] == "its 1st death"                                   # the wipe limit of the filter bar
    assert [r["verdict"] for r in late["records"]] == ["counted", "joined", "counted", "left out"]


def test_a_kept_read_is_the_read_it_kept(db):
    """A read is kept as JSON until it is removed: back from the database it is cut like the read itself (the
    actors' and abilities's ids were dictionary keys, which JSON writes as text)."""
    with patch("app.mechanics.BOSS_MECHANICS", RULES):
        data = T.read_pull(FakeWarcraftLogs(), CODE, 1)
        kept = T.keep_pull(db, CODE, 1, data)
        back = T.kept_pull(db, CODE, 1)
        abilities, records = T.live_abilities(back), T.live_records(back, "damage", 111, limit=2)
        same = T.live_abilities(data), T.live_records(data, "damage", 111, limit=2)
        newer = T.keep_pull(db, CODE, 2, T.read_pull(FakeWarcraftLogs(), CODE, 2))
        listed = T.kept_reads(db)

    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00", kept["read_at"])   # UTC, with its zone
    assert kept | {"read_at": None} == data | {"read_at": None}
    assert (back["read_at"], back["events"], back["deaths"]) == (kept["read_at"], data["events"], data["deaths"])
    assert type(next(iter(back["actors"]))) is int and type(next(iter(back["abilities"]))) is int
    assert (back["actors"][1]["name"], back["abilities"][111]["name"]) == ("Alice", "Slam")
    assert (abilities, records) == same
    assert [(r["player"], r["source"]) for r in records["records"][:2]] == [("Alice", "Gnarlroot")] * 2

    assert listed == [
        {"report_code": CODE, "wcl_fight_id": 2, "boss": "Gnarlroot", "difficulty": "Heroic", "events": 13,
         "read_at": newer["read_at"]},
        {"report_code": CODE, "wcl_fight_id": 1, "boss": "Gnarlroot", "difficulty": "Mythic", "events": 13,
         "read_at": kept["read_at"]}]                                                          # the newest first
    assert T.kept_pull(db, CODE, 3) is None
    assert T.remove_pull(db, CODE, 1) is True and T.remove_pull(db, CODE, 1) is False
    assert [r["wcl_fight_id"] for r in T.kept_reads(db)] == [2]


def test_the_client_reads_a_whole_pull_per_fight():
    from app.services.wcl import GET_ALL_DAMAGE_TAKEN_QUERY, GET_DEBUFFS_QUERY, WCLClient
    client = WCLClient("id", "secret")
    with patch.object(client, "_paged_events_per_fight", return_value=[]) as paged:
        assert client.fetch_all_damage_taken(CODE, [1, 2]) == []
        assert client.fetch_all_debuff_applications(CODE, [1]) == []
    assert paged.call_args_list[0].args == (GET_ALL_DAMAGE_TAKEN_QUERY, {
        1: {"code": CODE, "fightIds": [1]}, 2: {"code": CODE, "fightIds": [2]}})
    assert paged.call_args_list[1].args == (GET_DEBUFFS_QUERY, {
        1: {"code": CODE, "fightIds": [1], "filter": "type = 'applydebuff'"}})
    assert "filterExpression" not in GET_ALL_DAMAGE_TAKEN_QUERY and "hostilityType" not in GET_ALL_DAMAGE_TAKEN_QUERY


# --- The page's answers ---

def test_the_pages_answers(db, monkeypatch):
    from app.main import app
    import app.routers.rule_tester as answers

    rep, pull, who = _night(db)
    db.add(_ev(pull, who["Alice"], "slam", 111, 10, 100))
    db.commit()
    monkeypatch.setattr(answers, "session_for", lambda gid: sessionmaker(bind=db.get_bind())())
    monkeypatch.setattr(answers.guilds, "current_id", lambda: "main")
    client = TestClient(app)
    link = f"https://www.warcraftlogs.com/reports/{CODE}?fight=3"

    with patch("app.mechanics.BOSS_MECHANICS", RULES):
        report = client.get("/api/rule-tester/report", params={"q": link})
        one = client.get("/api/rule-tester/pull", params={"fight": pull.id})
        monkeypatch.setattr(answers, "client_for", lambda token=None: FakeWarcraftLogs())
        other = client.get("/api/rule-tester/report", params={"q": "Z" * 16})
        live = client.get("/api/rule-tester/live", params={"code": "Z" * 16, "fight": 1})
        ability = client.get("/api/rule-tester/ability",
                             params={"code": "Z" * 16, "fight": 1, "kind": "damage", "ability_id": 111})

    assert report.status_code == 200
    assert (report.json()["source"], report.json()["fight"], report.json()["code"]) == ("imported", 3, CODE)
    assert [p["id"] for p in report.json()["pulls"]] == [pull.id]
    assert one.status_code == 200
    assert (one.json()["pull"]["boss"], one.json()["limit"], len(one.json()["records"])) == ("Gnarlroot", 2, 1)

    assert other.status_code == 200
    assert (other.json()["source"], other.json()["fight"], [p["wcl_fight_id"] for p in other.json()["pulls"]]) == (
        "warcraft logs", None, [1, 2])
    assert (live.status_code, live.json()["events"], live.json()["deaths"], len(live.json()["abilities"])) == (
        200, 13, 2, 5)
    assert [rule["key"] for rule in live.json()["rules"]] == COLUMNS
    assert (ability.status_code, ability.json()["hits_total"], ability.json()["tracked"]["key"]) == (200, 2, "slam")


def test_a_read_is_kept_until_an_admin_removes_it(db, monkeypatch):
    """Opening a pull reads it from Warcraft Logs once and keeps it: the next opening, and its abilities'
    records, come from the kept read. Reading again asks Warcraft Logs and replaces it; removing takes it
    away, and the next opening reads anew."""
    from app.main import app
    import app.routers.rule_tester as answers

    monkeypatch.setattr(answers, "session_for", lambda gid: sessionmaker(bind=db.get_bind())())
    monkeypatch.setattr(answers.guilds, "current_id", lambda: "main")
    fake = FakeWarcraftLogs()
    monkeypatch.setattr(answers, "client_for", lambda token=None: fake)
    client = TestClient(app)
    one = {"code": "Z" * 16, "fight": 1}
    kept = lambda: [r["wcl_fight_id"] for r in client.get("/api/rule-tester/reads").json()["reads"]]
    whole = ["report", "damage", "debuffs", "deaths"]       # one read of a pull

    with patch("app.mechanics.BOSS_MECHANICS", RULES):
        first = client.get("/api/rule-tester/live", params=one)
        again = client.get("/api/rule-tester/live", params=one)
        ability = client.get("/api/rule-tester/ability", params=one | {"kind": "damage", "ability_id": 111})
    assert fake.reads == whole
    assert (first.status_code, again.status_code, ability.status_code) == (200, 200, 200)
    assert first.json() == again.json() and re.fullmatch(r".*\+00:00", first.json()["read_at"])
    assert ability.json()["hits_total"] == 2 and kept() == [1]

    with patch("app.mechanics.BOSS_MECHANICS", RULES):
        anew = client.post("/api/rule-tester/live/read", json=one)
    assert (anew.status_code, fake.reads) == (200, whole * 2)
    assert anew.json() | {"read_at": None} == first.json() | {"read_at": None} and kept() == [1]

    wrong = client.post("/api/rule-tester/live/remove", json=one | {"code": "abc"})
    removed = client.post("/api/rule-tester/live/remove", json=one)
    twice = client.post("/api/rule-tester/live/remove", json=one)
    assert (wrong.status_code, removed.status_code, twice.status_code) == (400, 200, 200)
    assert removed.json() == {"ok": True, "removed": True, "reads": []}
    assert twice.json() == {"ok": True, "removed": False, "reads": []}

    with patch("app.mechanics.BOSS_MECHANICS", RULES):
        back = client.get("/api/rule-tester/live", params=one)
    assert (back.status_code, fake.reads) == (200, whole * 3) and kept() == [1]


def test_the_pages_answers_to_what_went_wrong(db, monkeypatch):
    from app.main import app
    import app.routers.rule_tester as answers

    monkeypatch.setattr(answers, "session_for", lambda gid: sessionmaker(bind=db.get_bind())())
    monkeypatch.setattr(answers.guilds, "current_id", lambda: "main")
    client = TestClient(app)
    text = lambda answer: answer.json()["detail"]     # a sentence, as every refusal of the site

    bad = client.get("/api/rule-tester/report", params={"q": "not an address"})
    assert (bad.status_code, text(bad)) == (400, "That is not the address of a Warcraft Logs report.")
    gone = client.get("/api/rule-tester/pull", params={"fight": 9999})
    assert (gone.status_code, text(gone)) == (404, "The site holds no such pull.")
    short = client.get("/api/rule-tester/live", params={"code": "abc", "fight": 1})
    assert short.status_code == 400
    wrong_kind = client.get("/api/rule-tester/ability",
                            params={"code": CODE, "fight": 1, "kind": "heal", "ability_id": 1})
    assert wrong_kind.status_code == 400

    class NoReport:
        def fetch_report(self, code):
            return {"reportData": {"report": None}}

    monkeypatch.setattr(answers, "client_for", lambda token=None: NoReport())
    missing = client.get("/api/rule-tester/report", params={"q": "Z" * 16})
    assert (missing.status_code, text(missing)) == (404, "Warcraft Logs has no report with that code.")

    class NotFound:
        def fetch_report(self, code):
            request = httpx.Request("POST", "https://www.warcraftlogs.com/v2/gql")
            raise httpx.HTTPStatusError("no such report", request=request,
                                        response=httpx.Response(404, request=request))

    monkeypatch.setattr(answers, "client_for", lambda token=None: NotFound())
    missing = client.get("/api/rule-tester/report", params={"q": "Z" * 16})
    assert (missing.status_code, text(missing)) == (404, "Warcraft Logs has no report with that code.")

    class Refused:
        def fetch_report(self, code):
            raise httpx.ConnectError("no connection")

    monkeypatch.setattr(answers, "client_for", lambda token=None: Refused())
    silent = client.get("/api/rule-tester/report", params={"q": "Z" * 16})
    assert (silent.status_code, text(silent)) == (502, "Warcraft Logs did not answer.")

    from app.services.wcl import WCLRateLimited

    until = time.time() + 3600

    class Waiting:
        def fetch_report(self, code):
            raise WCLRateLimited(until)

    monkeypatch.setattr(answers, "client_for", lambda token=None: Waiting())
    waiting = client.get("/api/rule-tester/report", params={"q": "Z" * 16})
    assert waiting.status_code == 429
    assert re.fullmatch(r"Warcraft Logs allows requests again at \d\d:\d\d\.", text(waiting))   # Stockholm's clock
