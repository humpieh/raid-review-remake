import re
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


def _boss_options(html):
    select = re.search(r'<select[^>]*id="bossFilter".*?</select>', html, re.S).group(0)
    return re.findall(r'<option value="([^"]+)"', select)


def _sections(html):
    return re.findall(r'<h2 class="rr-section-title mb-0">([^<]+)</h2>', html)


def _expanded(html):
    return re.findall(r'<div class="collapse (show)?\s*" id="boss-\d+">', html)


def test_bosses_listed_in_raid_order_with_a_section_each(client, db):
    _seed(db)
    html = client.get("/mechanics").text
    assert _boss_options(html) == ["First Boss", "Second Boss", "Third Boss"]   # no "Untracked Boss"
    assert _sections(html) == ["First Boss", "Second Boss", "Third Boss"]   # "All bosses"
    assert _expanded(html) == ["", "", ""]                                 # all collapsed


def test_selected_boss_shows_only_its_section(client, db):
    _seed(db)
    html = client.get("/mechanics?boss=Second Boss").text
    assert _sections(html) == ["Second Boss"]
    assert _expanded(html) == ["show"]                                     # opened
    assert re.search(r'<option value="Second Boss" selected', html)


def test_unknown_boss_falls_back_to_all(client, db):
    _seed(db)
    assert _sections(client.get("/mechanics?boss=Nope").text) == ["First Boss", "Second Boss", "Third Boss"]


def test_night_filter_limits_bosses(client, db):
    _seed(db)
    html = client.get("/mechanics?night=2026-10-08").text
    assert _boss_options(html) == ["First Boss", "Third Boss"]
    assert re.search(r'<option value="2026-10-08" selected', html)


def test_empty_state_without_data(client):
    assert "No bosses with tracked mechanics" in client.get("/mechanics").text
