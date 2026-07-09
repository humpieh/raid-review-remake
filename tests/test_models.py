"""Step 3 test: verify tables are created and basic CRUD works."""
from datetime import datetime

from app.models import (
    CastEvent,
    Death,
    Fight,
    Raider,
    RaiderNote,
    RaiderStatus,
    Report,
    Tier,
    TrackedAbility,
)


def test_tier_create_and_read(db):
    tier = Tier(name="Test Tier", wcl_zone_id=999, is_current=True)
    db.add(tier)
    db.commit()
    found = db.query(Tier).filter(Tier.wcl_zone_id == 999).first()
    assert found is not None
    assert found.name == "Test Tier"
    assert found.is_current is True


def test_raider_create_and_read(db):
    raider = Raider(name="Tankzilla", role="tank", class_name="Warrior")
    db.add(raider)
    db.commit()
    found = db.query(Raider).filter(Raider.name == "Tankzilla").first()
    assert found is not None
    assert found.role == "tank"


def test_report_with_fights_deaths_casts(db):
    tier = Tier(name="T9", wcl_zone_id=1, is_current=True)
    raider = Raider(name="Player1", class_name="Mage")
    db.add_all([tier, raider])
    db.flush()

    report = Report(
        wcl_code="TESTCODE0001",
        tier_id=tier.id,
        report_date=datetime(2024, 1, 1),
        ingested_at=datetime.utcnow(),
    )
    db.add(report)
    db.flush()

    fight = Fight(
        report_id=report.id,
        wcl_fight_id=1,
        boss_name="Test Boss",
        difficulty=5,
        is_kill=True,
        pull_number=1,
        duration_ms=120_000,
        start_time_ms=1000,
        end_time_ms=121_000,
    )
    db.add(fight)
    db.flush()

    death = Death(
        fight_id=fight.id,
        raider_id=raider.id,
        report_code="TESTCODE0001",
        death_order=1,
        time_ms=60_000,
        ability_name="Slam",
        ability_id=99999,
    )
    db.add(death)

    cast = CastEvent(
        fight_id=fight.id,
        raider_id=raider.id,
        report_code="TESTCODE0001",
        event_type="defensive_cd",
        ability_name="Ice Block",
        ability_id=45438,
        time_ms=55_000,
    )
    db.add(cast)
    db.commit()

    assert db.query(Death).count() == 1
    assert db.query(CastEvent).count() == 1
    d = db.query(Death).first()
    assert d.death_order == 1
    assert d.ability_name == "Slam"


def test_raider_note_upsert(db):
    raider = Raider(name="Healer1", class_name="Paladin")
    db.add(raider)
    db.flush()

    note = RaiderNote(
        raider_id=raider.id,
        boss_name=None,
        officer_comment="Focus on defensives",
        focus_next_tier="Use Shield of Vengeance earlier",
        updated_at=datetime.utcnow(),
    )
    db.add(note)
    db.commit()

    found = db.query(RaiderNote).filter(RaiderNote.raider_id == raider.id).first()
    assert found.officer_comment == "Focus on defensives"


def test_tracked_ability(db):
    ta = TrackedAbility(ability_id=45438, ability_name="Ice Block", category="defensive_cd")
    db.add(ta)
    db.commit()
    assert db.query(TrackedAbility).count() == 1
    assert db.query(TrackedAbility).filter(TrackedAbility.category == "defensive_cd").count() == 1
