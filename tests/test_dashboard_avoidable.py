"""Dashboard: avoidable damage = the Mechanics page's counted mechanic damage, per raider."""
from datetime import datetime

from fastapi.testclient import TestClient

from app.database import get_db
from app.main import app
from app.models import Death, Fight, FightPlayer, MechanicEvent, Raider, Report, Tier

BOSS, KEY, ABILITY = "The Coiled Altar", "axe-grinder", 1285017    # a plain damage mechanic, tanks excluded


def test_avoidable_damage_counts_like_the_mechanics_page(db):
    tier = Tier(name="Zone", wcl_zone_id=1, is_current=True)
    db.add(tier)
    db.flush()
    rep = Report(wcl_code="D" * 16, tier_id=tier.id, report_date=datetime(2026, 10, 1), ingested_at=datetime.utcnow())
    db.add(rep)
    db.flush()
    pull = Fight(report_id=rep.id, wcl_fight_id=1, boss_name=BOSS, is_kill=False)
    other = Fight(report_id=rep.id, wcl_fight_id=2, boss_name="Some Boss Without Mechanics", is_kill=False)
    dps, tank, dead1, dead2 = Raider(name="Dps", role="dps"), Raider(name="Tank", role="tank"), Raider(name="A"), Raider(name="B")
    db.add_all([pull, other, dps, tank, dead1, dead2])
    db.flush()
    db.add_all([FightPlayer(fight_id=f.id, raider_id=dps.id, role="dps") for f in (pull, other)])
    db.add(FightPlayer(fight_id=pull.id, raider_id=tank.id, role="tank"))
    db.add_all([Death(fight_id=pull.id, raider_id=dead1.id, report_code=rep.wcl_code, death_order=1, time_ms=40_000),
                Death(fight_id=pull.id, raider_id=dead2.id, report_code=rep.wcl_code, death_order=2, time_ms=50_000)])
    db.add_all([
        MechanicEvent(fight_id=pull.id, raider_id=dps.id, mechanic=KEY, ability_id=ABILITY, time_ms=10_000, amount=300_000),
        MechanicEvent(fight_id=pull.id, raider_id=dps.id, mechanic=KEY, ability_id=ABILITY, time_ms=60_000, amount=999_999),  # after the 2nd death
        MechanicEvent(fight_id=pull.id, raider_id=tank.id, mechanic=KEY, ability_id=ABILITY, time_ms=10_000, amount=500_000),  # tanks excluded
    ])
    db.commit()

    app.dependency_overrides[get_db] = lambda: db
    try:
        stats = TestClient(app).get("/dashboard/stats").json()["stats"]
        boss_only = TestClient(app).get("/dashboard/stats", params={"boss": "Some Boss Without Mechanics"}).json()["stats"]
    finally:
        app.dependency_overrides.clear()

    assert stats["avoidable"] == {str(dps.id): 300_000}
    assert stats["avoidable_rate"][str(dps.id)] == 150_000      # over both their pulls in scope
    assert boss_only["avoidable"] == {}
