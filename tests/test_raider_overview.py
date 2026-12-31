"""Raider Overview as the Angular app reads it (GET /api/raiders/{id}): pulls are the pulls the raider was in,
not every pull of the boss; the Parses tab lists every kill per boss, oldest first."""
from datetime import datetime

from fastapi.testclient import TestClient

from app.database import get_db
from app.main import app
from app.models import Fight, FightPlayer, Raider, Report, Tier


def test_pulls_count_only_the_raiders_own_pulls(db):
    tier = Tier(name="Zone", wcl_zone_id=1, is_current=True)
    db.add(tier)
    db.flush()
    n1 = Report(wcl_code="A" * 16, tier_id=tier.id, report_date=datetime(2026, 10, 1), ingested_at=datetime.utcnow())
    n2 = Report(wcl_code="B" * 16, tier_id=tier.id, report_date=datetime(2026, 10, 8), ingested_at=datetime.utcnow())
    db.add_all([n1, n2])
    db.flush()
    fights = [Fight(report_id=n.id, wcl_fight_id=i, boss_name="Boss") for n in (n1, n2) for i in range(1, 6)]
    other_boss = Fight(report_id=n1.id, wcl_fight_id=9, boss_name="Other Boss")
    bench, regular = Raider(name="Bench"), Raider(name="Regular")
    db.add_all([*fights, other_boss, bench, regular])
    db.flush()
    db.add_all([FightPlayer(fight_id=f.id, raider_id=regular.id) for f in fights + [other_boss]])
    db.add_all([FightPlayer(fight_id=f.id, raider_id=bench.id) for f in fights[5:7]])   # 2 pulls on night 2 only
    db.commit()

    app.dependency_overrides[get_db] = lambda: db
    try:
        summary = TestClient(app).get(f"/api/raiders/{bench.id}").json()["boss_summary"]
    finally:
        app.dependency_overrides.clear()

    # One row per boss the raider played: the boss, its nights, the pulls and the pulls per night.
    rows = [(b["boss_name"], b["nights"], b["pulls"], b["night_pulls"]) for b in summary]
    assert rows == [("Boss", ["2026-10-08"], 2, {"2026-10-08": 2})]   # not 10 pulls; no "Other Boss" row


def test_parses_tab_lists_every_kill_per_boss(db):
    from app.models import KillParse
    tier = Tier(name="Zone", wcl_zone_id=1, is_current=True)
    db.add(tier)
    db.flush()
    rep = Report(wcl_code="C" * 16, tier_id=tier.id, report_date=datetime(2026, 10, 1), ingested_at=datetime.utcnow())
    db.add(rep)
    db.flush()
    k1, k2 = (Fight(report_id=rep.id, wcl_fight_id=i, boss_name="Boss", is_kill=True, start_time_ms=i) for i in (4, 9))
    wipe = Fight(report_id=rep.id, wcl_fight_id=2, boss_name="Other Boss", is_kill=False)
    me = Raider(name="Me")
    db.add_all([k1, k2, wipe, me])
    db.flush()
    db.add_all([FightPlayer(fight_id=f.id, raider_id=me.id) for f in (k1, k2, wipe)])
    db.add_all([KillParse(fight_id=k1.id, raider_id=me.id, metric="dps", parse_pct=96.4, amount=1),
                KillParse(fight_id=k2.id, raider_id=me.id, metric="dps", parse_pct=42, amount=1)])
    db.commit()

    app.dependency_overrides[get_db] = lambda: db
    try:
        parse_rows = TestClient(app).get(f"/api/raiders/{me.id}").json()["parse_rows"]
    finally:
        app.dependency_overrides.clear()

    # Every boss they pulled, each with its kills: oldest kill first, with its Warcraft Logs link.
    assert [(r["boss_name"], r["nights"]) for r in parse_rows] == [("Boss", ["2026-10-01"]), ("Other Boss", ["2026-10-01"])]
    boss, other = parse_rows
    assert [(k["parse"], k["link"]) for k in boss["kills"]] == [
        (96.4, f"https://www.warcraftlogs.com/reports/{'C' * 16}#fight=4&type=damage-done"),
        (42, f"https://www.warcraftlogs.com/reports/{'C' * 16}#fight=9&type=damage-done")]
    assert other["kills"] == []                                                   # pulled, no kill
