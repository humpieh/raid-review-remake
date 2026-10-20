from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.database import get_db
from app.main import app
from app.models import Fight, Report, Tier


@pytest.fixture()
def client(db):
    app.dependency_overrides[get_db] = lambda: db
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
    ])
    db.commit()


def _boss_buttons(html):
    import re
    return re.findall(r'<button type="button" data-boss="([^"]+)"', html)


def test_bosses_listed_in_raid_order(client, db):
    _seed(db)
    html = client.get("/mechanics").text
    assert _boss_buttons(html) == ["First Boss", "Second Boss", "Third Boss"]
    assert "Pick a boss above." in html


def test_selected_boss_is_highlighted(client, db):
    _seed(db)
    html = client.get("/mechanics?boss=Second Boss").text
    assert 'data-boss="Second Boss"\n          class="btn btn-sm btn-primary"' in html
    assert "<h4 class=\"mb-3\">Second Boss</h4>" in html


def test_unknown_boss_is_ignored(client, db):
    _seed(db)
    assert "Pick a boss above." in client.get("/mechanics?boss=Nope").text


def test_empty_state_without_data(client):
    assert "No bosses yet" in client.get("/mechanics").text
