"""The Bosses and Mechanics pages as JSON for the Angular app (docs/api/bosses.md, docs/api/mechanics.md):
GET /api/bosses and GET /api/mechanics answer what the pages are built from, as plain data, for the visitor's
guild and the difficulty they are looking at. The blame-by-hand routes of the Bosses page are here too."""
import json
import re
from contextlib import contextmanager
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from app import difficulty
from app.database import get_db
from app.death_limit import DEFAULT_DEATH_LIMIT
from app.dependencies import flash
from app.main import app
from app.mechanics import Mechanic, WipeTrigger
from app.models import Death, EncounterPhase, Fight, FightPlayer, MechanicEvent, Raider, Report, Tier, WipeBlame
from app.routers import bosses, mechanics
from app.routers.mechanics import plain_data

MYTHIC, HEROIC = difficulty.MYTHIC, difficulty.HEROIC     # said by name, like everywhere else

# One wipe trigger for a test boss: nothing here asks Warcraft Logs for egg carriers (no carrier_debuff).
TRIGGERS = {"Egg Boss": [WipeTrigger("viper", "Viper spawned", npc_game_id=1, phases=(1,),
                                    causes={"caustic": "Caustic Waves hatched their egg"})]}

MECHS = {"First Boss": [Mechanic("hit", "Hit", "Standing in the slam", (("damage", 111),))],
         "Second Boss": [Mechanic("slam", "Slam", "", (("damage", 222),))]}


@pytest.fixture()
def client(db):
    """The app on the test's database. Each request's session is told the difficulty its visitor looks at, as
    get_db does for a page (app/database.py); between requests the session sees every pull again."""
    def page_session():
        db.info["difficulty_view"] = difficulty.current_id()
        try:
            yield db
        finally:
            db.info.pop("difficulty_view", None)

    app.dependency_overrides[get_db] = page_session
    with patch.object(bosses, "WIPE_TRIGGERS", TRIGGERS):
        yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture()
def mechanics_client(client):
    with patch("app.routers.mechanics.BOSS_MECHANICS", MECHS):   # as the Mechanics page tests: "Untracked Boss" has none
        yield client


@contextmanager
def looking_at(db, shown):
    """The test's own session while it is a page's whose visitor looks at one difficulty."""
    db.info["difficulty_view"] = shown
    try:
        yield db
    finally:
        db.info.pop("difficulty_view", None)


def _seed_bosses(db):
    """The current tier holds "Boss" with test_bosses.py's four Mythic pulls and two Heroic ones, and "Egg Boss"
    with two Mythic pulls lost to the viper (one with a proven cause and a blame by hand, one with neither).
    An older tier has one pull of its own."""
    zone, old = Tier(name="Zone", wcl_zone_id=1, is_current=True), Tier(name="Old Zone", wcl_zone_id=2)
    db.add_all([zone, old])
    db.flush()
    report = lambda tier, day, code: Report(wcl_code=code * 16, tier_id=tier.id, report_date=day,
                                            ingested_at=datetime.utcnow())
    r1, r2 = report(zone, datetime(2026, 10, 1), "A"), report(zone, datetime(2026, 10, 8), "B")
    r_old = report(old, datetime(2026, 9, 3), "C")
    db.add_all([r1, r2, r_old])
    db.add_all([EncounterPhase(encounter_id=9, phase_id=1, name="Stage One"),
                EncounterPhase(encounter_id=9, phase_id=2, name="Stage Two")])
    db.flush()
    ph = lambda *s: json.dumps([[i + 1, t] for i, t in enumerate(s)])
    two = ph(0, 30_000)

    def fight(rep, n, boss, pct, phase, shown, kill=False, starts=ph(0), start=None, encounter=9, **lost):
        return Fight(report_id=rep.id, wcl_fight_id=n, boss_name=boss, pull_number=n, encounter_id=encounter,
                     fight_pct=pct, difficulty=shown, last_phase=phase, is_kill=kill,
                     start_time_ms=n * 1000 if start is None else start, duration_ms=60_000, phase_starts=starts, **lost)

    mythic = [fight(r1, 1, "Boss", 80.0, 1, MYTHIC), fight(r1, 2, "Boss", 45.5, 2, MYTHIC, starts=two),
              fight(r2, 1, "Boss", 30.0, 2, MYTHIC, starts=two), fight(r2, 2, "Boss", 0.0, 2, MYTHIC, kill=True, starts=two)]
    heroic = [fight(r1, 3, "Boss", 60.0, 1, HEROIC), fight(r2, 3, "Boss", 12.0, 2, HEROIC, starts=two)]
    # Lost to the viper. No phase names are stored for encounter 10: a boss in one phase.
    lost = [fight(r1, 10, "Egg Boss", 70.0, 1, MYTHIC, start=0, encounter=10, lost_at_ms=60_000, lost_to="viper",
                  lost_cause="caustic"),
            fight(r2, 10, "Egg Boss", 75.0, 1, MYTHIC, start=0, encounter=10, lost_at_ms=90_000, lost_to="viper")]
    heroic_lost = fight(r_old, 11, "Egg Boss", 70.0, 1, HEROIC, start=0, encounter=10, lost_at_ms=60_000,
                        lost_to="viper")
    alice, bob = Raider(name="Alice"), Raider(name="Bob")
    db.add_all(mythic + heroic + lost + [heroic_lost, fight(r_old, 1, "Old Boss", 50.0, 1, MYTHIC), alice, bob])
    db.flush()
    db.add_all([FightPlayer(fight_id=f.id, raider_id=r.id) for f in mythic + heroic + lost + [heroic_lost] for r in (alice, bob)])

    def death(f, r, order, t, ability):
        return Death(fight_id=f.id, raider_id=r.id, report_code="x", death_order=order, time_ms=t,
                     ability_name=ability, ability_id=1)

    db.add_all([death(mythic[0], alice, 1, 10_000, "Slam"), death(mythic[0], bob, 2, 20_000, "Slam"),
                death(mythic[1], alice, 1, 40_000, "Slam"),            # in Stage Two
                death(mythic[2], bob, 1, 50_000, "Beam"),
                death(mythic[3], bob, 1, 50_000, "Beam"),              # the kill pull: not a wipe, ignored
                death(heroic[0], alice, 1, 10_000, "Slam"), death(heroic[1], bob, 1, 50_000, "Beam"),
                WipeBlame(fight_id=lost[0].id, raider_id=alice.id),                             # the log's own blame
                WipeBlame(fight_id=lost[0].id, raider_id=bob.id, manual=True, note="VOD")])      # by hand
    db.commit()
    return SimpleNamespace(zone=zone, old=old, mythic=mythic, heroic=heroic, lost=lost, heroic_lost=heroic_lost,
                           alice=alice, bob=bob)


def _seed_mechanics(db):
    """Two nights. "First Boss" (tracked): two Mythic pulls and a Heroic one; "Second Boss" (tracked): one Mythic
    pull nobody is listed for; "Untracked Boss": no mechanics defined. Alice (dps) gets hit in every pull, Bob
    tanks, a hidden raider is hit too."""
    tier = Tier(name="Zone", wcl_zone_id=1, is_current=True)
    db.add(tier)
    db.flush()
    report = lambda day, code: Report(wcl_code=code * 16, tier_id=tier.id, report_date=datetime(2026, 10, day),
                                      ingested_at=datetime.utcnow())
    night1, night2 = report(1, "A"), report(8, "B")
    db.add_all([night1, night2])
    db.flush()
    fight = lambda rep, n, boss, shown: Fight(report_id=rep.id, wcl_fight_id=n, boss_name=boss, difficulty=shown,
                                              start_time_ms=n * 100)
    m1, m2, h1 = (fight(night1, 1, "First Boss", MYTHIC), fight(night2, 1, "First Boss", MYTHIC),
                  fight(night1, 2, "First Boss", HEROIC))
    second, untracked = fight(night1, 4, "Second Boss", MYTHIC), fight(night1, 3, "Untracked Boss", MYTHIC)
    alice, bob, hidden = (Raider(name=n, role=role, class_name=cls) for n, role, cls in
                          (("Alice", "dps", "Mage"), ("Bob", "tank", "Warrior"), ("Hidden", None, None)))
    hidden.is_active = False
    db.add_all([m1, m2, h1, second, untracked, alice, bob, hidden])
    db.flush()
    db.add_all([FightPlayer(fight_id=f.id, raider_id=r.id) for f in (m1, m2, h1, untracked) for r in (alice, bob, hidden)])

    def hit(f, r, t, amount):
        return MechanicEvent(fight_id=f.id, raider_id=r.id, mechanic="hit", ability_id=111, time_ms=t, amount=amount)

    db.add_all([hit(m1, alice, 1_000, 300), hit(m1, alice, 1_500, 200),     # Mythic, night 1: two hits, 500 damage
                hit(m2, alice, 5_000, 1_000),                                # Mythic, night 2: one hit
                hit(h1, alice, 2_000, 700), hit(h1, alice, 2_500, 100), hit(h1, alice, 9_000, 200),   # Heroic: three
                hit(m1, bob, 1_000, 5_000),                                   # while tanking: not counted
                hit(m1, hidden, 1_000, 9_999)])                               # a hidden raider: not listed
    db.commit()
    return SimpleNamespace(tier=tier, alice=alice, bob=bob)


def _player(r):
    return {"id": r.id, "name": r.name, "role": r.role, "class_name": r.class_name}


def _options(html, select_id):
    """A filter bar's option values, in order (_ui.html filter_bar)."""
    select = re.search(r'<select[^>]*id="%s".*?</select>' % select_id, html, re.S).group(0)
    return re.findall(r'<option value="([^"]*)"', select)


def _sections(html):
    return re.findall(r'<h2 class="rr-section-title mb-0">([^<]+)</h2>', html)


def _assert_plain(value, path="$"):
    """Only what JSON has is left: no ORM row, no dataclass, no tuple, no datetime, and every key a string."""
    assert type(value) in (dict, list) or value is None or type(value) in (str, bool, int, float), \
        f"{path}: a {type(value).__name__}"
    if type(value) is dict:
        for k, v in value.items():
            assert type(k) is str, f"{path}: the key {k!r}"
            _assert_plain(v, f"{path}.{k}")
    elif type(value) is list:
        for i, v in enumerate(value):
            _assert_plain(v, f"{path}[{i}]")


FILTERS = {"all_tiers", "selected_tier_id", "raid_nights", "selected_night", "boss_names", "selected_boss"}


def test_bosses_json_is_what_the_page_is_built_from(client, db):
    s = _seed_bosses(db)
    response = client.get("/api/bosses")
    assert response.status_code == 200 and response.headers["content-type"] == "application/json"
    data = response.json()
    assert set(data) == FILTERS | {"sections"}
    assert data["all_tiers"] == [{"id": s.zone.id, "name": "Zone", "is_current": True},
                                 {"id": s.old.id, "name": "Old Zone", "is_current": False}]
    assert (data["selected_tier_id"], data["selected_night"], data["selected_boss"]) == (s.zone.id, "", "")
    assert data["raid_nights"] == ["2026-10-08", "2026-10-01"]
    assert data["boss_names"] == [x["boss"] for x in data["sections"]] == ["Boss", "Egg Boss"]

    boss, eggs = data["sections"]
    with looking_at(db, MYTHIC):
        report = bosses.boss_report(db, s.zone.id, "Boss")
    assert (boss["pulls"], boss["kills"], boss["best"], boss["furthest"], boss["wipes"]) == (4, 1, 0.0, "Stage Two", 3)
    assert boss["first_kill"] == "2026-10-08 (pull 2)"
    assert boss["nights"] == report["nights"] == [
        {"night": "2026-10-01", "pulls": 2, "kills": 0, "best": 45.5, "avg": 62.75, "furthest": "Stage Two"},
        {"night": "2026-10-08", "pulls": 2, "kills": 1, "best": 0.0, "avg": 15.0, "furthest": "Stage Two"}]
    assert boss["end_phase"] == [["Stage One", 1], ["Stage Two", 2]] == [list(t) for t in report["end_phase"]]
    assert boss["deaths_by_phase"] == [["Stage One", 2], ["Stage Two", 2]]
    assert boss["first_deaths"] == [{"ability": "Slam", "ability_id": 1, "count": 2, "share": 2 / 3},
                                    {"ability": "Beam", "ability_id": 1, "count": 1, "share": 1 / 3}]
    assert {p["raider"]["name"]: (p["raider"], p["count"], p["wipe_pulls"], p["rate"]) for p in boss["first_dyers"]} == {
        "Alice": (_player(s.alice), 2, 3, 2 / 3), "Bob": (_player(s.bob), 2, 3, 2 / 3)}
    assert boss["lost_pulls"] == boss["lost_triggers"] == boss["lost_by"] == boss["lost_no_player"] == []

    chart = boss["chart"]
    assert set(chart) == {"w", "h", "points", "best", "nights", "grid", "bands", "by_phase", "top", "left", "right", "bottom"}
    assert (chart["w"], chart["h"], chart["by_phase"]) == (900, 230, True)
    assert [(p["night"], p["pull"], p["kill"], p["pct"], p["phase"], p["end_phase"], p["duration"], p["lost"])
            for p in chart["points"]] == [
        ("2026-10-01", 1, False, 80.0, "Stage One", 1, 60, None), ("2026-10-01", 2, False, 45.5, "Stage Two", 2, 60, None),
        ("2026-10-08", 1, False, 30.0, "Stage Two", 2, 60, None), ("2026-10-08", 2, True, 0.0, "Stage Two", 2, 60, None)]
    assert all(chart["left"] <= p["x"] <= chart["right"] and chart["top"] <= p["y"] <= chart["bottom"] for p in chart["points"])
    assert next(p for p in chart["points"] if p["kill"])["y"] == chart["bottom"]     # the kill at the very bottom
    assert [(b["label"], b["name"]) for b in chart["bands"]] == [("P1", "Stage One"), ("P2", "Stage Two")]
    assert [(n["x"], n["label"]) for n in chart["nights"]] == [(chart["points"][0]["x"], "10-01"), (chart["points"][2]["x"], "10-08")]
    assert len(chart["best"].split()) == 4                                             # the best-so-far line: one x,y per pull
    assert [g["label"] for g in chart["grid"]][0] == "100%" and [g["label"] for g in chart["grid"]][-1] == "0%"

    # The pulls lost to the viper: who the log blamed, who was blamed by hand (and the note), and the cause.
    assert (eggs["pulls"], eggs["kills"], eggs["wipes"], eggs["best"], eggs["first_kill"]) == (2, 0, 2, 70.0, None)
    assert eggs["lost_triggers"] == ["Viper spawned"]
    assert eggs["lost_pulls"] == [
        {"fight_id": s.lost[0].id, "night": "2026-10-01", "pull": 10, "at": "1:00", "trigger": "Viper spawned",
         "raiders": [_player(s.alice), _player(s.bob)], "by_hand": {str(s.bob.id): "VOD"},
         "cause": "Caustic Waves hatched their egg"},
        {"fight_id": s.lost[1].id, "night": "2026-10-08", "pull": 10, "at": "1:30", "trigger": "Viper spawned",
         "raiders": [], "by_hand": {}, "cause": None}]
    assert eggs["chart"]["points"][0]["lost"] == eggs["lost_pulls"][0]                # the chart's tooltip
    assert eggs["lost_by"] == [{"raider": _player(s.alice), "count": 1, "by_hand": 0},
                               {"raider": _player(s.bob), "count": 1, "by_hand": 1}]
    assert eggs["lost_no_player"] == [[None, 1]]                                      # cause unknown: for the owner's VOD
    assert (eggs["end_phase"], eggs["deaths_by_phase"], eggs["first_deaths"], eggs["first_dyers"]) == (
        [["Phase 1", 2]], [["Phase 1", 0]], [], [])          # no phase names stored: numbered
    assert eggs["chart"]["bands"] == [] and eggs["chart"]["by_phase"] is False


def test_bosses_page_and_json_are_built_from_the_same_data(client, db):
    s = _seed_bosses(db)
    html = client.get("/bosses").text
    data = client.get("/api/bosses").json()
    with looking_at(db, MYTHIC):
        assert data == plain_data(bosses.bosses_context(db))
    # What test_bosses.py reads off the page is what the JSON says.
    assert _sections(html) == [x["boss"] for x in data["sections"]]
    points = [p for x in data["sections"] for p in x["chart"]["points"]]
    assert html.count('class="pull"') == sum(not p["kill"] for p in points) == 5
    assert html.count('class="kill"') == sum(p["kill"] for p in points) == 1 and "Killed" in html
    assert re.findall(r'<tr data-fight="(\d+)"', html) == [
        str(l["fight_id"]) for x in data["sections"] for l in reversed(x["lost_pulls"])]     # newest first on the page
    assert "Caustic Waves hatched their egg" in html and ">Cause unknown, check VOD<" in html
    assert _options(html, "bossFilter") == [""] + data["boss_names"]
    assert _options(html, "nightFilter") == [""] + data["raid_nights"]
    assert _options(html, "tierFilter") == [str(t["id"]) for t in data["all_tiers"]]


def test_bosses_filters_are_the_pages_filters(client, db):
    s = _seed_bosses(db)
    one = client.get("/api/bosses", params={"boss": "Egg Boss"}).json()
    assert one["selected_boss"] == "Egg Boss" and [x["boss"] for x in one["sections"]] == ["Egg Boss"]
    assert _sections(client.get("/bosses", params={"boss": "Egg Boss"}).text) == ["Egg Boss"]
    every = client.get("/api/bosses", params={"boss": "Nope"}).json()               # not a boss of this tier: all of them
    assert every["selected_boss"] == "" and [x["boss"] for x in every["sections"]] == ["Boss", "Egg Boss"]
    night = client.get("/api/bosses", params={"night": "2026-10-01"}).json()
    assert night["selected_night"] == "2026-10-01"
    assert [(x["boss"], x["pulls"]) for x in night["sections"]] == [("Boss", 2), ("Egg Boss", 1)]
    old = client.get("/api/bosses", params={"tier_id": s.old.id}).json()
    assert (old["selected_tier_id"], old["raid_nights"], old["boss_names"]) == (s.old.id, ["2026-09-03"], ["Old Boss"])
    assert client.get("/api/bosses", params={"tier_id": "zone"}).status_code == 422


def test_a_visitor_looking_at_heroic_sees_heroic_pulls_on_the_bosses_page(client, db):
    s = _seed_bosses(db)
    assert client.get("/api/bosses").json()["boss_names"] == ["Boss", "Egg Boss"]   # Mythic until the visitor picks
    assert client.post("/view/difficulty", json={"difficulty": HEROIC}).json() == {
        "ok": True, "difficulty": HEROIC, "name": "Heroic"}
    data = client.get("/api/bosses").json()
    html = client.get("/bosses").text
    assert data["boss_names"] == ["Boss"]                     # Egg Boss was only pulled on Mythic
    (boss,) = data["sections"]
    assert (boss["pulls"], boss["kills"], boss["best"], boss["wipes"], boss["first_kill"]) == (2, 0, 12.0, 2, None)
    assert [(p["night"], p["pull"], p["pct"]) for p in boss["chart"]["points"]] == [
        ("2026-10-01", 3, 60.0), ("2026-10-08", 3, 12.0)]
    assert [(n["night"], n["pulls"], n["best"]) for n in boss["nights"]] == [("2026-10-01", 1, 60.0), ("2026-10-08", 1, 12.0)]
    assert (boss["end_phase"], boss["deaths_by_phase"]) == ([["Stage One", 1], ["Stage Two", 1]],) * 2
    assert {p["raider"]["name"]: p["count"] for p in boss["first_dyers"]} == {"Alice": 1, "Bob": 1}
    assert _sections(html) == ["Boss"] and html.count('class="pull"') == 2


def test_mechanics_json_is_what_the_page_is_built_from(mechanics_client, db):
    s = _seed_mechanics(db)
    response = mechanics_client.get("/api/mechanics")
    assert response.status_code == 200 and response.headers["content-type"] == "application/json"
    data = response.json()
    assert set(data) == FILTERS | {"sections"}
    assert data["all_tiers"] == [{"id": s.tier.id, "name": "Zone", "is_current": True}]
    assert (data["selected_tier_id"], data["selected_night"], data["selected_boss"]) == (s.tier.id, "", "")
    assert data["raid_nights"] == ["2026-10-08", "2026-10-01"]
    assert data["boss_names"] == [x["boss"] for x in data["sections"]] == ["First Boss", "Second Boss"]   # not "Untracked Boss"

    first, second = data["sections"]
    assert set(first) == {"boss", "mechanics", "rows", "totals"}
    assert first["mechanics"] == [{"key": "hit", "label": "Hit", "note": "Standing in the slam"}]
    assert first["totals"] == {"hit": 3}
    assert first["rows"] == [
        {"raider": _player(s.alice), "pulls": 2, "counts": {"hit": 3}, "total": 3, "per_pull": 1.5,
         "damage": 1500, "damage_by": {"hit": 1500}, "damage_per_pull": 750.0},
        {"raider": _player(s.bob), "pulls": 2, "counts": {"hit": None}, "total": 0, "per_pull": 0.0,      # tanked: "—"
         "damage": 0, "damage_by": {"hit": 0}, "damage_per_pull": 0.0}]
    with looking_at(db, MYTHIC):
        rows = mechanics._mechanic_rows(db, s.tier.id, "First Boss")
    assert [(r["raider"].name, r["pulls"], r["counts"], r["total"], r["per_pull"], r["damage"]) for r in rows] == [
        ("Alice", 2, {"hit": 3}, 3, 1.5, 1500), ("Bob", 2, {"hit": None}, 0, 0.0, 0)]
    assert second == {"boss": "Second Boss", "mechanics": [{"key": "slam", "label": "Slam", "note": ""}],
                      "rows": [], "totals": {"slam": 0}}


def test_mechanics_page_and_json_are_built_from_the_same_data(mechanics_client, db):
    _seed_mechanics(db)
    html = mechanics_client.get("/mechanics").text
    data = mechanics_client.get("/api/mechanics").json()
    with looking_at(db, MYTHIC):
        assert data == plain_data(mechanics.mechanics_context(db))
    assert _sections(html) == [x["boss"] for x in data["sections"]]
    assert _options(html, "bossFilter") == [""] + data["boss_names"]
    first = data["sections"][0]
    assert re.findall(r'data-sort="([^"]+)" class="text-nowrap mech-player', html)[:2] == [r["raider"]["name"] for r in first["rows"]]
    assert re.findall(r'mech-total" data-sort="(\d+)"', html)[:2] == [str(r["total"]) for r in first["rows"]]
    assert 'title="Not counted for tanks">—' in html                          # the "—" cell: Bob's role, from the JSON row
    assert 'Hit <strong>3</strong>' in html                                   # the chip: the per-mechanic total


def test_mechanics_filters_are_the_pages_filters(mechanics_client, db):
    _seed_mechanics(db)
    one = mechanics_client.get("/api/mechanics", params={"boss": "Second Boss"}).json()
    assert one["selected_boss"] == "Second Boss" and [x["boss"] for x in one["sections"]] == ["Second Boss"]
    assert _sections(mechanics_client.get("/mechanics", params={"boss": "Second Boss"}).text) == ["Second Boss"]
    every = mechanics_client.get("/api/mechanics", params={"boss": "Nope"}).json()
    assert every["selected_boss"] == "" and [x["boss"] for x in every["sections"]] == ["First Boss", "Second Boss"]
    night = mechanics_client.get("/api/mechanics", params={"night": "2026-10-08"}).json()
    assert night["selected_night"] == "2026-10-08"
    assert _options(mechanics_client.get("/mechanics", params={"night": "2026-10-08"}).text, "bossFilter") == ["", "First Boss"]
    assert [x["boss"] for x in night["sections"]] == ["First Boss"]
    (row, tank), = [x["rows"][:2] for x in night["sections"]]
    assert (row["raider"]["name"], row["pulls"], row["counts"], row["per_pull"], row["damage"]) == ("Alice", 1, {"hit": 1}, 1.0, 1000)
    assert tank["counts"] == {"hit": None}


def test_a_visitor_looking_at_heroic_sees_heroic_pulls_on_the_mechanics_page(mechanics_client, db):
    s = _seed_mechanics(db)
    assert mechanics_client.get("/api/mechanics").json()["boss_names"] == ["First Boss", "Second Boss"]   # Mythic first
    assert mechanics_client.post("/view/difficulty", json={"difficulty": HEROIC}).json()["name"] == "Heroic"
    data = mechanics_client.get("/api/mechanics").json()
    assert data["boss_names"] == ["First Boss"]           # Second Boss was only pulled on Mythic
    (alice, bob), = [x["rows"] for x in data["sections"]]
    assert alice == {"raider": _player(s.alice), "pulls": 1, "counts": {"hit": 3}, "total": 3, "per_pull": 3.0,
                     "damage": 1000, "damage_by": {"hit": 1000}, "damage_per_pull": 1000.0}
    assert (bob["pulls"], bob["counts"]) == (1, {"hit": None})
    assert _sections(mechanics_client.get("/mechanics").text) == ["First Boss"]


def _plain_route_answer(db, build, route):
    """What the route itself hands back, without TestClient or FastAPI's encoder in between."""
    with looking_at(db, MYTHIC):
        context = build(db)
        response = route(tier_id=None, night=None, boss=None, db=db, limit=DEFAULT_DEATH_LIMIT)
    db.close()                                   # detached from the session: nothing may be loaded on demand now
    answer = json.loads(response.body)
    _assert_plain(answer)
    assert answer == plain_data(context)
    assert json.dumps(answer, separators=(",", ":")) == response.body.decode()   # nothing depended on the encoder
    return answer


def test_bosses_json_is_plain_data(client, db):
    s = _seed_bosses(db)
    assert _plain_route_answer(db, bosses.bosses_context, bosses.bosses_json) == client.get("/api/bosses").json()


def test_mechanics_json_is_plain_data(mechanics_client, db):
    _seed_mechanics(db)
    assert _plain_route_answer(db, mechanics.mechanics_context, mechanics.mechanics_json) == mechanics_client.get("/api/mechanics").json()


def test_plain_data_turns_rows_and_dates_into_json_and_refuses_the_rest(db):
    s = _seed_bosses(db)
    assert plain_data([s.alice, s.zone, (1, 2), {"by_hand": {s.bob.id: "VOD"}}]) == [
        _player(s.alice), {"id": s.zone.id, "name": "Zone", "is_current": True}, [1, 2], {"by_hand": {str(s.bob.id): "VOD"}}]
    assert plain_data([datetime(2026, 10, 1, 20, 30), date(2026, 10, 1), None, True, 2.5]) == [
        "2026-10-01T20:30:00", "2026-10-01", None, True, 2.5]
    assert plain_data(Mechanic("hit", "Hit", "Standing in the slam", (("damage", 111),), exclude_roles=("healer",))) == {
        "key": "hit", "label": "Hit", "note": "Standing in the slam"}
    with pytest.raises(TypeError, match="Request"):
        plain_data(object.__new__(Request))
    with pytest.raises(TypeError, match="Report"):
        plain_data(s.zone.reports[0])            # an ORM row no page shows as it is: not silently dumped
    with pytest.raises(TypeError, match="key"):
        plain_data({None: 1})


def test_json_calls_leave_the_flash_messages_to_the_pages(client, db):
    @app.get("/_flash")
    def _flash(request: Request):
        flash(request, "Kept for the page", "info")
        return {"ok": True}

    try:
        client.get("/_flash")
        for path in ("/api/bosses", "/api/mechanics"):
            assert set(client.get(path).json()) == FILTERS | {"sections"}    # no flash, no request, no helpers
        assert "Kept for the page" in client.get("/bosses").text
    finally:
        app.router.routes.remove(next(r for r in app.router.routes if getattr(r, "path", "") == "/_flash"))


def test_without_a_tier_both_answer_with_empty_filters(client):
    for path in ("/api/bosses", "/api/mechanics"):
        assert client.get(path).json() == {
            "all_tiers": [], "selected_tier_id": None, "raid_nights": [], "selected_night": "",
            "boss_names": [], "selected_boss": "", "sections": []}


def test_blame_by_hand_routes(client, db):
    """GET /bosses/blame/candidates lists a lost pull's players; POST /bosses/blame and /bosses/blame/remove
    change the data (docs/api/bosses.md)."""
    s = _seed_bosses(db)
    candidates = client.get("/bosses/blame/candidates", params={"fight_id": s.lost[0].id})
    assert candidates.status_code == 200 and candidates.json() == {"players": [
        {"id": s.alice.id, "name": "Alice", "class_name": None, "carrier": False, "blamed": True},
        {"id": s.bob.id, "name": "Bob", "class_name": None, "carrier": False, "blamed": True}]}
    unblamed = client.get("/bosses/blame/candidates", params={"fight_id": s.lost[1].id}).json()
    assert [p["blamed"] for p in unblamed["players"]] == [False, False]
    assert client.post("/bosses/blame", json={"fight_id": s.lost[1].id, "raider_ids": [s.alice.id], "note": "  Walked into it "}
                       ).json() == {"ok": True}
    (pull,) = [l for l in client.get("/api/bosses", params={"boss": "Egg Boss"}).json()["sections"][0]["lost_pulls"]
               if l["cause"] is None]
    assert (pull["raiders"], pull["by_hand"]) == ([_player(s.alice)], {str(s.alice.id): "Walked into it"})
    assert client.post("/bosses/blame/remove", json={"fight_id": s.lost[1].id, "raider_ids": [s.alice.id]}).json() == {"ok": True}
    (pull,) = [l for l in client.get("/api/bosses", params={"boss": "Egg Boss"}).json()["sections"][0]["lost_pulls"]
               if l["cause"] is None]
    assert (pull["raiders"], pull["by_hand"]) == ([], {})
    # Only a pull lost to a wipe trigger, of the difficulty the visitor looks at, can be blamed.
    mythic_id, heroic_lost_id, alice_id = s.mythic[0].id, s.heroic_lost.id, s.alice.id
    db.expunge_all()                             # as a page's fresh session: db.get asks the database again
    assert client.get("/bosses/blame/candidates", params={"fight_id": mythic_id}).status_code == 404
    assert client.get("/bosses/blame/candidates", params={"fight_id": heroic_lost_id}).status_code == 404   # a Heroic pull
    for path in ("/bosses/blame", "/bosses/blame/remove"):
        refused = client.post(path, json={"fight_id": mythic_id, "raider_ids": [alice_id]})
        assert (refused.status_code, refused.json()) == (
            400, {"detail": "Only a pull lost to a wipe trigger can be blamed by hand."})
    assert client.post("/bosses/blame", json={"raider_ids": [s.alice.id]}).status_code == 422     # no fight_id
