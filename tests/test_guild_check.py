"""Guild check: another guild's logs in a scratch DB, scout-mode import, rates vs their own average."""
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import (CastEvent, Death, Fight, FightPlayer, KillParse, MechanicEvent, Raider, Report, Tier,
                        TrackedAbility, UtilityEvent)
from app.routers.guild_check import MIN_PULLS, _tone, guild_report
from app.services import guild_check
from app.services.ingestion import run_ingestion
from tests.test_ingestion import _make_wcl_mock, _seed_tracked_abilities


@patch("app.services.ingestion.WCLClient")
def test_scout_import_fetches_deaths_only_no_defensives_utility_or_parses(MockWCL, db):
    wcl = _make_wcl_mock()
    MockWCL.return_value = wcl
    _seed_tracked_abilities(db)
    run_ingestion("ABCDEFGH12345678", db, scout=True)
    assert db.query(Fight).count() == 3 and db.query(Death).count() > 0
    assert db.query(CastEvent).count() == 0 and db.query(UtilityEvent).count() == 0
    assert db.query(KillParse).count() == 0
    wcl.fetch_all_casts.assert_not_called()
    wcl.fetch_utility.assert_not_called()
    wcl.fetch_rankings.assert_not_called()


@patch("app.services.ingestion.current_name", lambda n: "Renamed")
@patch("app.services.ingestion.WCLClient")
def test_scout_import_keeps_names_as_logged(MockWCL, db):
    MockWCL.return_value = _make_wcl_mock()
    run_ingestion("ABCDEFGH12345678", db, scout=True)
    assert "Renamed" not in {r.name for r in db.query(Raider)}


def test_tone_vs_own_average():
    assert _tone(0, 0.5) == "good"
    assert _tone(0.5, 0.5) == "good"
    assert _tone(0.7, 0.5) == "warn"
    assert _tone(0.76, 0.5) == "bad"
    assert _tone(None, 0.5) == ""


def _seed(db, pulls=12):
    tier = Tier(name="Zone", wcl_zone_id=1)
    db.add(tier)
    db.flush()
    rep = Report(wcl_code="A" * 16, tier_id=tier.id, title="Their night", report_date=datetime(2026, 11, 1),
                 ingested_at=datetime.utcnow())
    db.add(rep)
    db.flush()
    fights = [Fight(report_id=rep.id, wcl_fight_id=i, boss_name="Sszorak", pull_number=i, is_kill=(i == pulls),
                    start_time_ms=0, duration_ms=60_000) for i in range(1, pulls + 1)]
    a, b, c = Raider(name="Ann", class_name="Mage"), Raider(name="Ben", class_name="Rogue"), Raider(name="Cy")
    db.add_all(fights + [a, b, c])
    db.flush()
    db.add_all([FightPlayer(fight_id=f.id, raider_id=r.id, role="dps") for f in fights for r in (a, b)])
    db.add_all([FightPlayer(fight_id=f.id, raider_id=c.id, role="dps") for f in fights[:3]])   # 3 pulls only
    # Ann dies first on 4 wipes, Ben second on 2 of them; Ben stands in 6 puddles (3 s+ apart), Ann in 0.
    for f in fights[:4]:
        db.add(Death(fight_id=f.id, raider_id=a.id, report_code="x", death_order=1, counts_from=1, time_ms=10_000))
    for f in fights[:2]:
        db.add(Death(fight_id=f.id, raider_id=b.id, report_code="x", death_order=2, counts_from=2, time_ms=20_000))
    for i in range(6):
        db.add(MechanicEvent(fight_id=fights[i].id, raider_id=b.id, mechanic="caustic-residue", ability_id=1296667,
                             time_ms=5_000))
    db.commit()
    return a, b, c


def test_guild_report_rates_and_colours(db):
    a, b, c = _seed(db)
    rep = guild_report(db, None, limit=2)
    rows = {r["raider"].name: r for r in rep["rows"]}
    assert rep["pulls"] == 12 and rep["wipes"] == 11
    ann, ben, cy = rows["Ann"], rows["Ben"], rows["Cy"]
    assert (ann["deaths"]["n"], ann["first"]["n"], ann["wipe_pulls"]) == (4, 4, 11)
    assert (ben["deaths"]["n"], ben["first"]["n"]) == (2, 0)
    assert ben["mech"]["n"] == 6 and ben["mech"]["rate"] == pytest.approx(0.5)
    # Guild average: all deaths over all wipe pulls (11 + 11 + 3).
    assert rep["avg"]["deaths"] == pytest.approx(6 / 25)
    assert ann["deaths"]["tone"] == "bad" and ben["deaths"]["tone"] == "good"
    assert ben["mech"]["tone"] == "bad" and ann["mech"]["tone"] == "good"
    # Under MIN_PULLS: listed, not judged, sorted last.
    assert cy["few"] and cy["deaths"]["tone"] == "" and rep["rows"][-1]["raider"].name == "Cy"
    col = next(i for i, col in enumerate(rep["columns"]) if col["key"] == ("Sszorak", "caustic-residue"))
    assert ben["cells"][col]["n"] == 6 and ben["cells"][col]["rate"] == pytest.approx(0.5)
    assert cy["cells"][col]["few"] and cy["cells"][col]["pulls"] == 3
    assert rep["reports"][0]["title"] == "Their night" and rep["reports"][0]["pulls"] == 12


def test_guild_report_wipe_limit_one(db):
    _seed(db)
    rows = {r["raider"].name: r for r in guild_report(db, "Sszorak", limit=1)["rows"]}
    assert rows["Ben"]["deaths"]["n"] == 0   # his deaths were the 2nd of the pull


def test_page_and_clear_use_the_scratch_db(tmp_path, monkeypatch):
    monkeypatch.setattr(guild_check, "SCRATCH_DB", tmp_path / "guildcheck.db")
    guild_check.clear()
    client = TestClient(app)
    assert "Paste a few of their logs" in client.get("/guild-check").text
    db = guild_check.scratch_session()
    a_id, b_id = (r.id for r in _seed(db)[:2])
    db.close()
    page = client.get("/guild-check").text
    assert "Ben" in page and "Their night" in page and 'href="/raiders/' not in page.split('data-ui="guild-table"')[1]
    assert f'href="/guild-check/raiders/{b_id}"' in page and "page-common.js" in page   # player links, column sort
    assert client.post("/guild-check/clear").json() == {"ok": True}
    assert not (tmp_path / "guildcheck.db").exists()


def test_player_summary_reads_the_scratch_db_read_only(tmp_path, monkeypatch):
    monkeypatch.setattr(guild_check, "SCRATCH_DB", tmp_path / "guildcheck.db")
    guild_check.clear()
    client = TestClient(app)
    db = guild_check.scratch_session()
    a_id, b_id = (r.id for r in _seed(db)[:2])
    db.close()
    page = client.get(f"/guild-check/raiders/{a_id}").text
    assert "Ann" in page and "Sszorak" in page and "← Guild check" in page
    # Only the tabs a scout import fills, and nothing that writes: no edit / hide / Improve.
    assert "#mechanicsTab" in page and "#timelineTab" in page
    for gone in ("#improveTab", "#toolsTab", "#parsesTab", "/hide", "/update", "editRaiderModal"):
        assert gone not in page, gone
    assert "var rrStore = true" in page   # our rr_* session filters left alone
    assert client.get("/guild-check/raiders/9999", follow_redirects=False).headers["location"] == "/guild-check"
    guild_check.clear()


def test_start_replaces_and_rejects_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(guild_check, "SCRATCH_DB", tmp_path / "guildcheck.db")
    queued = []
    monkeypatch.setattr(guild_check.queue, "enqueue", lambda code: queued.append(code))
    with pytest.raises(ValueError):
        guild_check.start(["  "])
    codes = guild_check.start(["https://www.warcraftlogs.com/reports/ABCDEFGH12345678#fight=3",
                               "ABCDEFGH12345678", "ZZZZZZZZ12345678"])
    assert codes == queued == ["ABCDEFGH12345678", "ZZZZZZZZ12345678"]
