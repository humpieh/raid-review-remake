"""Heroic and Mythic pulls side by side (app/difficulty.py): both are imported, a page's session sees the
difficulty its visitor looks at, and a mechanic counts on both unless its definition says otherwise."""
import copy
from datetime import datetime
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app import difficulty
from app.database import get_db
from app.main import app
from app.mechanics import Mechanic, avoidable_hits, count_hits, mechanic_for, tracked_on
from app.models import Death, Fight, Report, Raider, Tier
from app.services.ingestion import run_ingestion


def _pulls(db, difficulties):
    """One report with a pull of each given difficulty; every pull with one death of P."""
    tier = Tier(name="Raid", wcl_zone_id=53, is_current=True)
    db.add(tier)
    db.flush()
    report = Report(wcl_code="A" * 16, tier_id=tier.id, report_date=datetime(2026, 12, 1), ingested_at=datetime.utcnow())
    db.add(report)
    raider = Raider(name="P")
    db.add(raider)
    db.flush()
    for n, d in enumerate(difficulties, 1):
        fight = Fight(report_id=report.id, wcl_fight_id=n, boss_name="Boss", difficulty=d, is_kill=False, pull_number=n)
        db.add(fight)
        db.flush()
        db.add(Death(fight_id=fight.id, raider_id=raider.id, report_code="A" * 16, death_order=1, time_ms=1000))
    db.commit()


def test_names_and_messages():
    assert difficulty.name(4) == "Heroic" and difficulty.name(5) == "Mythic" and difficulty.name(3) == "Normal"
    assert difficulty.is_tracked("4") and difficulty.is_tracked(5)
    assert not difficulty.is_tracked(3) and not difficulty.is_tracked("heroic") and not difficulty.is_tracked(None)
    assert difficulty.of_pulls([{"difficulty": 5}] * 3) == "3 Mythic pulls"
    assert difficulty.of_pulls([{"difficulty": 4}] * 2 + [{"difficulty": 5}] * 3) == "2 Heroic, 3 Mythic pulls"
    assert difficulty.of_pulls([]) == "0 pulls"


def test_a_page_session_sees_the_difficulty_it_is_shown(db):
    _pulls(db, (4, 4, 5))
    db.info["difficulty_view"] = None
    assert db.query(Fight).count() == 3
    db.info["difficulty_view"] = 5
    assert db.query(Fight).count() == 1                                            # straight
    assert db.query(Death).join(Fight, Fight.id == Death.fight_id).count() == 1   # through another table
    assert db.query(Report).filter(Report.id.in_(db.query(Fight.report_id))).count() == 1   # in a subquery
    assert db.query(Report).count() == 1                                           # without fights: left alone
    db.info["difficulty_view"] = 4
    assert db.query(Fight).count() == 2
    db.info["difficulty_view"] = None
    assert db.query(Fight).count() == 3                 # sessions not told (imports, background work) see all


def test_the_switch_counts_every_difficulty_and_the_visitor_picks_one(db):
    _pulls(db, (4, 4, 5))
    db.info["difficulty_view"] = 5                      # a page's session, shown Mythic
    token = difficulty.use(5)
    try:
        nav = difficulty.nav(db)
    finally:
        difficulty.forget(token)
    assert nav["current"] == 5 and nav["name"] == "Mythic"
    assert nav["options"] == [{"id": 4, "name": "Heroic", "pulls": 2}, {"id": 5, "name": "Mythic", "pulls": 1}]
    assert db.info["difficulty_view"] == 5               # the page's session is as it was


def test_the_visitor_picks_the_difficulty_in_their_session(db):
    """The switch's route keeps the choice in the visitor's session; every request then shows it, the switch the
    app's shell reads (GET /api/context) among them. Another visitor's choice is their own."""
    _pulls(db, (4, 4, 5))
    shown = []

    @app.get("/_shown_difficulty")
    def _shown_difficulty():
        shown.append(difficulty.current_id())
        return {"difficulty": difficulty.current_id()}

    app.dependency_overrides[get_db] = lambda: db
    try:
        mine, other = TestClient(app), TestClient(app)
        assert other.get("/_shown_difficulty").json()["difficulty"] == difficulty.DEFAULT
        answer = mine.post("/view/difficulty", json={"difficulty": 4}).json()
        assert answer == {"ok": True, "difficulty": 4, "name": "Heroic"}
        assert mine.get("/_shown_difficulty").json()["difficulty"] == 4
        assert other.get("/_shown_difficulty").json()["difficulty"] == difficulty.DEFAULT
        assert mine.post("/view/difficulty", json={"difficulty": 3}).status_code == 400    # not tracked
        switch = mine.get("/api/context")
        assert switch.status_code == 200 and switch.headers["content-type"].startswith("application/json")
        assert switch.json()["difficulty"] == {"current": 4, "name": "Heroic", "options": [
            {"id": 4, "name": "Heroic", "pulls": 2}, {"id": 5, "name": "Mythic", "pulls": 1}]}
    finally:
        app.dependency_overrides.clear()
        app.router.routes.remove(next(r for r in app.router.routes if getattr(r, "path", "") == "/_shown_difficulty"))
    assert shown == [difficulty.DEFAULT, 4, difficulty.DEFAULT]


def test_a_mechanic_counts_on_both_difficulties_unless_it_says_otherwise():
    both = Mechanic("both", "Both", "", (("damage", 1),))
    mythic_only = Mechanic("mythic", "Mythic only", "", (("damage", 2),), difficulties=(5,))
    assert tracked_on(both, 4) and tracked_on(both, 5)
    assert tracked_on(mythic_only, 5) and not tracked_on(mythic_only, 4)
    with patch("app.mechanics.BOSS_MECHANICS", {"Boss": [both, mythic_only]}):
        assert mechanic_for("Boss", "damage", 1, 4).key == "both"
        assert mechanic_for("Boss", "damage", 2, 5).key == "mythic"
        assert mechanic_for("Boss", "damage", 2, 4) is None
        assert mechanic_for("Boss", "damage", 2).key == "mythic"       # not asked: as before


def test_fester_burst_counts_once_per_time_the_player_got_it():
    """Owner (2026-12-20): one fail per application of the debuff. Its ticks are one application, however
    many landed (a death or an immunity midway cuts them short)."""
    outside = Mechanic("fester-outside", "Outside Fester Burst", "", (("damage", 1310763),),
                       ticks_only=True, application_gap_ms=5_000)
    ticks = [1000 * i for i in range(12)]             # 12 s of ticks, one a second
    assert count_hits(ticks) == 12                    # by default every tick is a hit
    assert count_hits(ticks, outside.application_gap_ms) == 1
    assert count_hits(ticks[:3], outside.application_gap_ms) == 1                # died or immuned midway
    assert count_hits(ticks + [t + 60_000 for t in ticks], outside.application_gap_ms) == 2   # got it twice
    with patch("app.mechanics.BOSS_MECHANICS", {"Boss": [outside]}):
        events = ([{"abilityGameID": 1310763, "timestamp": t, "tick": True} for t in ticks]
                  + [{"abilityGameID": 1310763, "timestamp": 0, "tick": False}])   # the impact on everyone
        assert avoidable_hits("Boss", events) == 1


@patch("app.services.ingestion.WCLClient")
def test_heroic_pulls_are_imported_next_to_mythic_ones_and_numbered_apart(MockWCL, db):
    from tests.test_ingestion import FIXTURES, _make_wcl_mock, _seed_tracked_abilities
    data = copy.deepcopy(FIXTURES["report_metadata"])
    rpt = data["reportData"]["report"]
    mythic = sorted(f["id"] for f in rpt["fights"] if f.get("difficulty") == 5 and f.get("kill") is not None)
    next_id = max(f["id"] for f in rpt["fights"]) + 1
    for fid in mythic:                                  # the same pulls on Heroic, after the Mythic ones
        heroic = copy.deepcopy(next(f for f in rpt["fights"] if f["id"] == fid))
        heroic.update(id=next_id, difficulty=4)
        next_id += 1
        rpt["fights"].append(heroic)
    mock = _make_wcl_mock()
    MockWCL.return_value = mock
    _seed_tracked_abilities(db)
    mock.fetch_report.return_value = data

    report = run_ingestion("ABCDEFGH12345678", db)

    assert db.query(Fight).count() == 2 * len(mythic) == 6
    by_difficulty = {d: [f.pull_number for f in db.query(Fight).filter(Fight.difficulty == d).order_by(Fight.wcl_fight_id)]
                     for d in (4, 5)}
    assert by_difficulty == {4: [1, 2, 3], 5: [1, 2, 3]}   # numbered per boss and difficulty
    assert difficulty.of_pulls(report.fights) == "3 Heroic, 3 Mythic pulls"


@patch("app.services.ingestion.WCLClient")
def test_a_log_without_heroic_or_mythic_pulls_says_so(MockWCL, db):
    from tests.test_ingestion import FIXTURES, _make_wcl_mock, _seed_tracked_abilities
    data = copy.deepcopy(FIXTURES["report_metadata"])
    for fight in data["reportData"]["report"]["fights"]:
        if fight.get("difficulty") == 5:
            fight["difficulty"] = 3                    # Normal only
    mock = _make_wcl_mock()
    MockWCL.return_value = mock
    _seed_tracked_abilities(db)
    mock.fetch_report.return_value = data
    with pytest.raises(ValueError, match="No Heroic or Mythic boss fights"):
        run_ingestion("ABCDEFGH12345678", db)
