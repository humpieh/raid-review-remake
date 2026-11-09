"""Name changes: an old character name's data is filed under the current name."""
from datetime import datetime

from app.models import Death, Fight, FightPlayer, Raider, RaiderRename, RaiderStatus, Report, Tier, WipeBlame
from app.services.raider_names import current_name, load_renames, merge_renamed


def test_current_name(db):
    db.add(RaiderRename(old_name="Bramwick", new_name="Fenwick"))
    db.commit()
    renames = load_renames(db)
    assert current_name("Bramwick", renames) == "Fenwick"
    assert current_name("Kestrel", renames) == "Kestrel"


def test_merge_moves_rows_and_drops_the_old_raider(db):
    tier = Tier(name="Zone", wcl_zone_id=1)
    db.add(tier)
    db.flush()
    rep = Report(wcl_code="M" * 16, tier_id=tier.id)
    db.add(rep)
    db.flush()
    f1, f2 = Fight(report_id=rep.id, wcl_fight_id=1, boss_name="Ula'tek"), Fight(report_id=rep.id, wcl_fight_id=2, boss_name="Ula'tek")
    old, new = Raider(name="Bramwick"), Raider(name="Fenwick")
    db.add_all([f1, f2, old, new, RaiderRename(old_name="Bramwick", new_name="Fenwick")])
    db.flush()
    db.add_all([
        Death(fight_id=f1.id, raider_id=old.id, report_code=rep.wcl_code, death_order=1, counts_from=1, time_ms=1),
        Death(fight_id=f2.id, raider_id=new.id, report_code=rep.wcl_code, death_order=1, counts_from=1, time_ms=2),
        FightPlayer(fight_id=f1.id, raider_id=old.id), FightPlayer(fight_id=f2.id, raider_id=new.id),
        WipeBlame(fight_id=f1.id, raider_id=old.id),
        RaiderStatus(raider_id=old.id, status="yellow", updated_at=datetime.utcnow()),
        RaiderStatus(raider_id=new.id, status="green", updated_at=datetime.utcnow()),
    ])
    db.flush()

    merge_renamed(db)

    assert [r.name for r in db.query(Raider)] == ["Fenwick"]
    assert db.query(Death).filter_by(raider_id=new.id).count() == 2
    assert db.query(FightPlayer).filter_by(raider_id=new.id).count() == 2
    assert db.query(WipeBlame).filter_by(raider_id=new.id).count() == 1
    assert [s.status for s in db.query(RaiderStatus)] == ["green"]
