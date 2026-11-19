"""A blamed player's own egg events stand for their hit on a pull lost to a viper; without a stored detail they
show the pull's cause (owner, 2026-11-19: 10-22 #16, Fenwick blinked onto Dellaris and died before the
Noxious Splash debuff landed, so no "collided with" was stored and the reason was blank)."""
from app.mechanics import counted_events
from app.models import Fight, FightPlayer, MechanicEvent, Raider, Report, Tier, WipeBlame

SPLASH = 1307635


def test_blamed_own_event_without_detail_shows_the_cause(db):
    tier = Tier(name="Zone", wcl_zone_id=1)
    db.add(tier)
    db.flush()
    rep = Report(wcl_code="B" * 16, tier_id=tier.id)
    db.add(rep)
    db.flush()
    f = Fight(report_id=rep.id, wcl_fight_id=16, boss_name="Ula'tek", is_kill=False, start_time_ms=0,
              lost_to="viper", lost_at_ms=119_362, lost_cause="collision", lost_from_deaths=1)
    me, other = Raider(name="Me", role="dps"), Raider(name="Other", role="dps")
    db.add_all([f, me, other])
    db.flush()
    db.add_all([FightPlayer(fight_id=f.id, raider_id=r.id, role="dps") for r in (me, other)]
               + [WipeBlame(fight_id=f.id, raider_id=r.id) for r in (me, other)]
               + [MechanicEvent(fight_id=f.id, raider_id=me.id, mechanic="egg-hatched", ability_id=SPLASH, time_ms=119_460, amount=540_000),
                  MechanicEvent(fight_id=f.id, raider_id=other.id, mechanic="egg-hatched", ability_id=SPLASH, time_ms=119_376,
                                amount=306_000, detail="collided with Me")])
    db.commit()

    got = {e.raider_id: e.detail for e in counted_events(db, [f.id])}
    assert got == {me.id: "their eggs collided", other.id: "collided with Me"}
