"""A mechanic taken off one pull by hand (owner, 2026-11-02: 11-01 pull 25, the tank turned Ula'tek) isn't
counted there for anyone, on any page; other mechanics and other pulls still count."""
from app.mechanics import counted_events
from app.models import Fight, FightPlayer, MechanicEvent, Raider, Report, ScrubbedMechanic, Tier

WAVES = 1292403


def test_scrubbed_mechanic_is_not_counted_on_that_pull(db):
    tier = Tier(name="Zone", wcl_zone_id=1)
    db.add(tier)
    db.flush()
    rep = Report(wcl_code="S" * 16, tier_id=tier.id)
    db.add(rep)
    db.flush()
    p25, p26 = (Fight(report_id=rep.id, wcl_fight_id=n, boss_name="Ula'tek", is_kill=False) for n in (25, 26))
    me = Raider(name="Me", role="dps")
    db.add_all([p25, p26, me])
    db.flush()
    db.add_all([FightPlayer(fight_id=f.id, raider_id=me.id, role="dps") for f in (p25, p26)])
    for f in (p25, p26):
        db.add_all([MechanicEvent(fight_id=f.id, raider_id=me.id, mechanic="caustic-waves", ability_id=WAVES, time_ms=15_000),
                    MechanicEvent(fight_id=f.id, raider_id=me.id, mechanic="falling-debris", ability_id=1286885, time_ms=16_000)])
    db.add(ScrubbedMechanic(report_code=rep.wcl_code, wcl_fight_id=25, mechanic="caustic-waves", note="tank turned the boss"))
    db.commit()

    got = sorted((e.fight_id, e.mechanic) for e in counted_events(db, [p25.id, p26.id]))
    assert got == [(p25.id, "falling-debris"), (p26.id, "caustic-waves"), (p26.id, "falling-debris")]
