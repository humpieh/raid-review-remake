"""Blames added by hand (Bosses page): counted like automatic ones, kept through a re-import."""
import pytest

from app.models import Fight, ManualBlame, Raider, Report, Tier, WipeBlame
from app.services.manual_blames import add_blames, remove_blame, sync_manual_blames


def _pull(db, code="M" * 16, lost=True):
    tier = Tier(name="Zone", wcl_zone_id=1)
    db.add(tier)
    db.flush()
    rep = Report(wcl_code=code, tier_id=tier.id)
    db.add(rep)
    db.flush()
    f = Fight(report_id=rep.id, wcl_fight_id=3, boss_name="Ula'tek", lost_at_ms=114_806 if lost else None,
              lost_to="viper" if lost else None, lost_cause="ran-out" if lost else None)
    a, b = Raider(name="Emberly"), Raider(name="Jorvik")
    db.add_all([f, a, b])
    db.flush()
    return rep, f, a, b


def _blames(db, f):
    return sorted((db.get(Raider, b.raider_id).name, b.manual, b.note) for b in db.query(WipeBlame).filter_by(fight_id=f.id))


def test_add_and_remove(db):
    rep, f, a, b = _pull(db)
    db.add(WipeBlame(fight_id=f.id, raider_id=b.id))   # an automatic blame
    db.flush()
    add_blames(db, f.id, [a.id, b.id], "  Wild Charge into Mojo ")
    assert _blames(db, f) == [("Emberly", True, "Wild Charge into Mojo"), ("Jorvik", False, None)]
    remove_blame(db, f.id, b.id)                       # the automatic one stays
    remove_blame(db, f.id, a.id)
    assert _blames(db, f) == [("Jorvik", False, None)]
    assert db.query(ManualBlame).count() == 0


def test_kept_through_a_reimport(db):
    rep, f, a, b = _pull(db)
    add_blames(db, f.id, [a.id], "")
    # a re-import deletes the fights and their blames and makes new rows
    db.query(WipeBlame).delete()
    db.delete(f)
    db.flush()
    new = Fight(report_id=rep.id, wcl_fight_id=3, boss_name="Ula'tek", lost_at_ms=114_806, lost_to="viper")
    db.add(new)
    db.flush()
    sync_manual_blames(db, rep.wcl_code)
    assert _blames(db, new) == [("Emberly", True, None)]


def test_only_pulls_lost_to_a_trigger(db):
    rep, f, a, b = _pull(db, lost=False)
    with pytest.raises(ValueError):
        add_blames(db, f.id, [a.id])
