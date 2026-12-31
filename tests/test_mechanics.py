from datetime import datetime
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.database import get_db
from app.main import app
from app.mechanics import Mechanic
from app.models import Fight, Report, Tier


MECHS = {name: [Mechanic("hit", "Hit", "", (("damage", 1),))] for name in ("First Boss", "Second Boss", "Third Boss")}


@pytest.fixture()
def client(db):
    app.dependency_overrides[get_db] = lambda: db
    with patch("app.routers.mechanics.BOSS_MECHANICS", MECHS):   # "Untracked Boss" has none
        yield TestClient(app)
    app.dependency_overrides.clear()


def _seed(db):
    tier = Tier(name="Zone", wcl_zone_id=1, is_current=True)
    db.add(tier)
    db.flush()
    night1 = Report(wcl_code="A" * 16, tier_id=tier.id, report_date=datetime(2026, 10, 1), ingested_at=datetime.utcnow())
    night2 = Report(wcl_code="B" * 16, tier_id=tier.id, report_date=datetime(2026, 10, 8), ingested_at=datetime.utcnow())
    db.add_all([night1, night2])
    db.flush()
    db.add_all([
        Fight(report_id=night1.id, wcl_fight_id=1, boss_name="First Boss", start_time_ms=100),
        Fight(report_id=night1.id, wcl_fight_id=2, boss_name="Second Boss", start_time_ms=900),
        Fight(report_id=night2.id, wcl_fight_id=1, boss_name="Third Boss", start_time_ms=50),
        Fight(report_id=night2.id, wcl_fight_id=2, boss_name="First Boss", start_time_ms=10),
        Fight(report_id=night1.id, wcl_fight_id=3, boss_name="Untracked Boss", start_time_ms=1500),
    ])
    db.commit()


def _sections(data):
    """The bosses the answer has a section for, in order."""
    return [s["boss"] for s in data["sections"]]


def test_bosses_listed_in_raid_order_with_a_section_each(client, db):
    _seed(db)
    data = client.get("/api/mechanics").json()
    assert data["boss_names"] == ["First Boss", "Second Boss", "Third Boss"]   # no "Untracked Boss"
    assert _sections(data) == ["First Boss", "Second Boss", "Third Boss"]     # "All bosses"


def test_selected_boss_shows_only_its_section(client, db):
    _seed(db)
    data = client.get("/api/mechanics", params={"boss": "Second Boss"}).json()
    assert data["selected_boss"] == "Second Boss"
    assert _sections(data) == ["Second Boss"]


def test_unknown_boss_falls_back_to_all(client, db):
    _seed(db)
    data = client.get("/api/mechanics", params={"boss": "Nope"}).json()
    assert data["selected_boss"] == ""
    assert _sections(data) == ["First Boss", "Second Boss", "Third Boss"]


def test_night_filter_limits_bosses(client, db):
    _seed(db)
    data = client.get("/api/mechanics", params={"night": "2026-10-08"}).json()
    assert data["selected_night"] == "2026-10-08"
    assert data["boss_names"] == ["First Boss", "Third Boss"]
