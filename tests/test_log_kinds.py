"""What a log holds (Mythic pulls, Heroic pulls, pulls below Heroic) and the difficulty check behind the Ingest
page's two import buttons (owner, 2026-12-24)."""
import time
from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app import guilds
from app.database import get_db
from app.difficulty import HEROIC, MYTHIC
from app.main import app
from app.routers import wcl
from app.services import log_kinds

MIXED, HEROIC_ONLY, LOWER_ONLY = "MIXEDMIXEDMIXED1", "HEROICHEROICHERO2", "LOWLOWLOWLOWLOW3"


@pytest.fixture()
def client(db):
    """The pages with a guild database that has its tables, as the Ingest tests give it."""
    app.dependency_overrides[get_db] = lambda: db
    wcl._reports_cache.clear()
    yield TestClient(app)   # no `with`: skip lifespan (migrations target the real DB)
    app.dependency_overrides.clear()


@contextmanager
def _same_database(db):
    """The guild's own session, as far as the router is concerned. On the site it is the database the page's
    session is on too; here the test's database is in memory, so it is handed over as it is, and stays open."""
    yield db


def _fights(*difficulties):
    return [{"difficulty": d, "kill": i % 2 == 0} for i, d in enumerate(difficulties)]


def _listed(*codes):
    wcl._reports_cache[guilds.current_id()] = {
        "at": time.time(),
        "data": {"user": "abe", "guild": "Skitsamma", "guild_missing": False,
                 "reports": [{"code": code, "title": code, "startTime": i} for i, code in enumerate(codes)]},
    }


def test_kind_of_reads_the_difficulties_of_a_logs_boss_pulls():
    assert log_kinds.kind_of(_fights(MYTHIC, MYTHIC)) == {"mythic": True, "heroic": False, "lower": False}
    assert log_kinds.kind_of(_fights(HEROIC, HEROIC)) == {"mythic": False, "heroic": True, "lower": False}
    assert log_kinds.kind_of(_fights(MYTHIC, HEROIC, MYTHIC)) == {"mythic": True, "heroic": True, "lower": False}
    assert log_kinds.kind_of(_fights(3)) == {"mythic": False, "heroic": False, "lower": True}
    assert log_kinds.kind_of(_fights(MYTHIC, 3)) == {"mythic": True, "heroic": False, "lower": True}
    # A row that is not a boss pull (no kill) does not count.
    assert log_kinds.kind_of([{"difficulty": MYTHIC, "kill": None}]) == {"mythic": False, "heroic": False, "lower": False}
    # A log Warcraft Logs would not show is remembered too, so it is not asked for again.
    assert log_kinds.kind_of(None) == {**log_kinds.MISSING}


def test_each_log_is_read_once_and_the_list_knows_what_was_read(client):
    gid = guilds.current_id()
    log_kinds.forget(gid)
    fights = {MIXED: _fights(MYTHIC, HEROIC), HEROIC_ONLY: _fights(HEROIC), LOWER_ONLY: _fights(3)}
    wcl_client = MagicMock()
    wcl_client.fetch_fight_difficulties.side_effect = lambda codes: {code: fights[code] for code in codes}
    _listed(MIXED, HEROIC_ONLY, LOWER_ONLY)
    log_kinds.record(gid, {"OLDOLDOLDOLDOLD4": {"mythic": True, "heroic": False, "lower": False, "missing": True}})
    with patch("app.services.wcl_auth.get_user_token", return_value="tok"), \
         patch("app.services.guild_logs.client_for", return_value=wcl_client):
        first = client.post("/wcl/reports/check").json()
        again = client.post("/wcl/reports/check").json()
        listed = client.get("/wcl/reports").json()
    assert first["checked"] == 3 and first["waitingForWcl"] is None
    assert first["kinds"] == {MIXED: {"mythic": True, "heroic": True, "lower": False},
                              HEROIC_ONLY: {"mythic": False, "heroic": True, "lower": False},
                              LOWER_ONLY: {"mythic": False, "heroic": False, "lower": True}}
    assert again == {"kinds": {}, "checked": 0, "waitingForWcl": None}   # known now: nothing is read again
    wcl_client.fetch_fight_difficulties.assert_called_once()
    assert [r["kinds"] for r in listed["reports"]] == [
        {"mythic": True, "heroic": True, "lower": False},
        {"mythic": False, "heroic": True, "lower": False},
        {"mythic": False, "heroic": False, "lower": True},
    ]


def test_an_imported_log_is_known_from_its_pulls_and_is_never_read(db, client):
    """Its Heroic and Mythic pulls are stored, each under its own difficulty (app/difficulty.py): the list knows
    the log from them, and the check leaves it out."""
    from datetime import datetime

    from app.models import Fight, Report, Tier

    gid = guilds.current_id()
    log_kinds.forget(gid)
    tier = Tier(name="Raid", wcl_zone_id=53, is_current=True)
    db.add(tier)
    db.flush()
    report = Report(wcl_code=MIXED, tier_id=tier.id, ingested_at=datetime.utcnow())
    db.add(report)
    db.flush()
    db.add_all([Fight(report_id=report.id, wcl_fight_id=n, boss_name="Boss", difficulty=d, is_kill=False, pull_number=n)
                for n, d in enumerate((HEROIC, MYTHIC), 1)])
    db.commit()

    wcl_client = MagicMock()
    wcl_client.fetch_fight_difficulties.side_effect = lambda codes: {code: _fights(HEROIC) for code in codes}
    _listed(MIXED, HEROIC_ONLY)
    with patch("app.services.wcl_auth.get_user_token", return_value="tok"), \
         patch("app.services.guild_logs.client_for", return_value=wcl_client), \
         patch("app.routers.wcl.session_for", lambda guild: _same_database(db)):
        checked = client.post("/wcl/reports/check").json()
        listed = client.get("/wcl/reports").json()
    assert checked["checked"] == 1                       # only the log that is not imported
    wcl_client.fetch_fight_difficulties.assert_called_once_with([HEROIC_ONLY])
    assert [r["kinds"] for r in listed["reports"]] == [
        {"mythic": True, "heroic": True, "lower": False},      # from its stored pulls
        {"mythic": False, "heroic": True, "lower": False},     # from the check
    ]
