import copy
"""Ingestion logic, death capping, and cast event filtering."""
import json
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import Base, CastEvent, Death, Fight, KillParse, Raider, Report, Tier, TrackedAbility
from app.services.ingestion import ingest_report, run_ingestion

FIXTURES = json.loads((Path(__file__).parent / "fixtures" / "sample_report.json").read_text())


def _make_wcl_mock(report_key="report_metadata", deaths_key="deaths_all_fights", casts_key="casts_all_fights"):
    mock = MagicMock()
    mock.fetch_report.return_value = FIXTURES[report_key]
    mock.fetch_all_deaths.return_value = FIXTURES[deaths_key]["reportData"]["report"]["events"]["data"]
    mock.fetch_all_casts.return_value = FIXTURES[casts_key]["reportData"]["report"]["events"]["data"]
    return mock


def _seed_tracked_abilities(db):
    db.add_all([
        TrackedAbility(ability_id=45438, ability_name="Ice Block",        category="defensive_cd"),
        TrackedAbility(ability_id=642,   ability_name="Divine Shield",    category="defensive_cd"),
        TrackedAbility(ability_id=31224, ability_name="Cloak of Shadows", category="defensive_cd"),
        TrackedAbility(ability_id=5512,  ability_name="Healthstone",      category="hp_pot"),
    ])
    db.flush()


def _another_guild_db():
    """A second guild: its own, empty database (hosted, each guild has its own schema)."""
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


@patch("app.services.ingestion.WCLClient")
def test_ingestion_creates_report_and_fights(MockWCL, db):
    MockWCL.return_value = _make_wcl_mock()
    _seed_tracked_abilities(db)

    report = run_ingestion("https://www.warcraftlogs.com/reports/ABCDEFGH12345678", db)

    assert report.wcl_code == "ABCDEFGH12345678"
    assert db.query(Tier).count() == 1
    assert db.query(Fight).count() == 3   # 3 mythic fights in the fixture
    assert db.query(Report).count() == 1


@patch("app.services.ingestion.WCLClient")
def test_death_capping_at_max_death_limit(MockWCL, db):
    """Fight 1 has 3 deaths in the fixture: all stored (cap 5); with a cap of 2, only 2."""
    MockWCL.return_value = _make_wcl_mock()
    _seed_tracked_abilities(db)

    with patch("app.services.ingestion.MAX_DEATH_LIMIT", 2):
        run_ingestion("ABCDEFGH12345678", db)

    fight1 = db.query(Fight).filter(Fight.wcl_fight_id == 1).first()
    deaths_fight1 = db.query(Death).filter(Death.fight_id == fight1.id).count()
    assert deaths_fight1 == 2, f"Expected 2 deaths in fight 1, got {deaths_fight1}"

    # fight 2: 1 death → 1 stored
    fight2 = db.query(Fight).filter(Fight.wcl_fight_id == 2).first()
    deaths_fight2 = db.query(Death).filter(Death.fight_id == fight2.id).count()
    assert deaths_fight2 == 1

    # Total deaths: 2 + 1 + 1 = 4 (not 5, because fight 1 is capped)
    assert db.query(Death).count() == 4


@patch("app.services.ingestion.WCLClient")
def test_death_order_is_sequential(MockWCL, db):
    MockWCL.return_value = _make_wcl_mock()
    _seed_tracked_abilities(db)

    run_ingestion("ABCDEFGH12345678", db)

    fight1 = db.query(Fight).filter(Fight.wcl_fight_id == 1).first()
    deaths = (
        db.query(Death)
        .filter(Death.fight_id == fight1.id)
        .order_by(Death.death_order)
        .all()
    )
    assert [d.death_order for d in deaths] == [1, 2, 3]
    assert [d.counts_from for d in deaths] == [1, 2, 3]
    # First death is at 50000 (Tankzilla), second at 60000 (Healbot)
    assert deaths[0].time_ms == 50000
    assert deaths[1].time_ms == 60000


@patch("app.services.ingestion.WCLClient")
def test_battle_rezzed_player_dying_again_is_a_second_death(MockWCL, db):
    """Owner, 2026-10-30: a battle-rezzed player's second death counts (and toward the limit)."""
    mock = _make_wcl_mock()
    rezzed = {"timestamp": 55000, "type": "death", "targetID": 1, "sourceID": 5, "abilityGameID": 425001, "fight": 1}
    mock.fetch_all_deaths.return_value = mock.fetch_all_deaths.return_value + [rezzed]
    MockWCL.return_value = mock
    _seed_tracked_abilities(db)

    run_ingestion("ABCDEFGH12345678", db)

    fight1 = db.query(Fight).filter(Fight.wcl_fight_id == 1).first()
    deaths = db.query(Death).filter(Death.fight_id == fight1.id).order_by(Death.death_order).all()
    assert [(d.raider_id, d.time_ms, d.death_order) for d in deaths][:2] == [
        (deaths[0].raider_id, 50000, 1), (deaths[0].raider_id, 55000, 2)]
    assert [d.death_order for d in deaths] == [1, 2, 3, 4]


@patch("app.services.ingestion.WCLClient")
def test_cast_events_stored_for_tracked_abilities(MockWCL, db):
    """3 defensive CDs and 1 hp_pot in the fixture → 4 cast events stored."""
    MockWCL.return_value = _make_wcl_mock()
    _seed_tracked_abilities(db)

    run_ingestion("ABCDEFGH12345678", db)

    assert db.query(CastEvent).count() == 4
    defensive_casts = db.query(CastEvent).filter(CastEvent.event_type == "defensive_cd").count()
    hp_pot_casts    = db.query(CastEvent).filter(CastEvent.event_type == "hp_pot").count()
    assert defensive_casts == 3
    assert hp_pot_casts == 1


@patch("app.services.ingestion.WCLClient")
def test_raiders_auto_created_from_events(MockWCL, db):
    MockWCL.return_value = _make_wcl_mock()
    _seed_tracked_abilities(db)

    run_ingestion("ABCDEFGH12345678", db)

    raiders = db.query(Raider).all()
    names = {r.name for r in raiders}
    # All 4 players from the fixture should be present
    assert {"Tankzilla", "Healbot", "Dpsmax", "Moredps"}.issubset(names)


@patch("app.services.ingestion.WCLClient")
def test_duplicate_report_raises(MockWCL, db):
    MockWCL.return_value = _make_wcl_mock()
    _seed_tracked_abilities(db)

    run_ingestion("ABCDEFGH12345678", db)

    with pytest.raises(ValueError, match="already been ingested"):
        run_ingestion("ABCDEFGH12345678", db)


@patch("app.services.ingestion.WCLClient")
def test_tier_auto_detected_from_zone(MockWCL, db):
    MockWCL.return_value = _make_wcl_mock()
    _seed_tracked_abilities(db)

    run_ingestion("ABCDEFGH12345678", db)

    tier = db.query(Tier).first()
    assert tier.wcl_zone_id == 39
    assert tier.name == "Amirdrassil, the Dream's Hope"
    assert tier.is_current is True


def test_the_pages_follow_the_newest_log(db):
    """A log newer than every other the guild holds makes its raid the one the pages show (owner, 2027-01-01): a
    new season's first log switches by itself, and so does the night's log when the pages were left on a raid
    before. A re-import, an older log, or a raid of the past imported for its history never moves the pages."""
    abyss = Tier(name="The Venomous Abyss", wcl_zone_id=53, is_current=True)
    db.add(abyss)
    db.flush()
    db.add(Report(wcl_code="A" * 16, tier_id=abyss.id, report_date=datetime(2026, 12, 20), ingested_at=datetime.utcnow()))

    def imported(code: str, tier: Tier, date: datetime, force: bool = False) -> Report:
        """ingest_report with the reading of Warcraft Logs left out: the log's row, as the import leaves it."""
        report = Report(wcl_code=code, tier_id=tier.id, report_date=date, ingested_at=datetime.utcnow())
        db.add(report)
        db.flush()
        with patch("app.services.ingestion.run_ingestion", return_value=report):
            ingest_report(f"https://www.warcraftlogs.com/reports/{code}", db, force=force)
        return report

    def shown():
        return [t.name for t in db.query(Tier).filter(Tier.is_current == True)]   # noqa: E712

    # The new raid's first log: newer than every other, so the tier the import just made is the one shown.
    core = Tier(name="The Worldcore", wcl_zone_id=54, is_current=False)
    db.add(core)
    db.flush()
    imported("B" * 16, core, datetime(2027, 2, 24))
    assert shown() == ["The Worldcore"]

    # An admin goes back to the raid before to check facts: a re-import of one of its older logs leaves them there.
    abyss.is_current, core.is_current = True, False
    db.commit()
    imported("C" * 16, abyss, datetime(2026, 10, 14), force=True)
    assert shown() == ["The Venomous Abyss"]

    # The night's log, newer than every other, brings the pages back to the raid being raided.
    imported("D" * 16, core, datetime(2027, 2, 26))
    assert shown() == ["The Worldcore"]

    # A raid of the past imported for its history: its tier is added, and the pages stay.
    past = Tier(name="Nerub-ar Palace", wcl_zone_id=142, is_current=False)
    db.add(past)
    db.flush()
    imported("E" * 16, past, datetime(2025, 9, 10))
    assert shown() == ["The Worldcore"]


@patch("app.services.ingestion.WCLClient")
def test_deep_link_fields_stored(MockWCL, db):
    """Deaths and CastEvents must store report_code for deep-link building."""
    MockWCL.return_value = _make_wcl_mock()
    _seed_tracked_abilities(db)

    run_ingestion("ABCDEFGH12345678", db)

    death = db.query(Death).first()
    assert death.report_code == "ABCDEFGH12345678"
    assert death.time_ms > 0

    cast = db.query(CastEvent).first()
    assert cast.report_code == "ABCDEFGH12345678"
    assert cast.time_ms > 0


@patch("app.services.ingestion.WCLClient")
def test_pull_numbers_sequential_per_boss(MockWCL, db):
    """The 3 Gnarlroot fights in the fixture should get pull numbers 1, 2, 3."""
    MockWCL.return_value = _make_wcl_mock()
    _seed_tracked_abilities(db)

    run_ingestion("ABCDEFGH12345678", db)

    fights = db.query(Fight).order_by(Fight.wcl_fight_id).all()
    pull_numbers = [f.pull_number for f in fights]
    assert pull_numbers == [1, 2, 3]


@patch("app.services.ingestion.WCLClient")
def test_update_imports_only_the_pulls_added_since(MockWCL, db):
    """A log still being written to: Update adds the new pulls and leaves the stored ones alone."""
    full = FIXTURES["report_metadata"]
    first_two = copy.deepcopy(full)
    rpt = first_two["reportData"]["report"]
    mythic = sorted(f["id"] for f in rpt["fights"] if f.get("difficulty") == 5 and f.get("kill") is not None)
    rpt["fights"] = [f for f in rpt["fights"] if f["id"] != mythic[-1]]
    mock = _make_wcl_mock()
    MockWCL.return_value = mock
    _seed_tracked_abilities(db)

    mock.fetch_report.return_value = first_two
    run_ingestion("ABCDEFGH12345678", db)
    assert db.query(Fight).count() == 2
    deaths_before = db.query(Death).count()

    mock.fetch_report.return_value = full
    mock.fetch_all_deaths.reset_mock()
    report = run_ingestion("ABCDEFGH12345678", db, update=True)
    assert report.new_pulls == 1
    assert mock.fetch_all_deaths.call_args.args[1] == [mythic[-1]]      # WCL asked about the new pull only
    fights = db.query(Fight).order_by(Fight.wcl_fight_id).all()
    assert [f.pull_number for f in fights] == [1, 2, 3]                 # numbering continues
    assert db.query(Report).count() == 1
    # Deaths of the stored pulls aren't duplicated (the mock returns every fight's deaths; only the new pull's are kept).
    assert db.query(Death).filter(Death.fight_id != fights[-1].id).count() == deaths_before

    assert run_ingestion("ABCDEFGH12345678", db, update=True).new_pulls == 0   # nothing new
    assert db.query(Fight).count() == 3


@patch("app.services.ingestion.WCLClient")
def test_a_pull_the_guild_holds_from_another_log_of_the_raid_is_not_imported_twice(MockWCL, db):
    """Two members log one night (owner, 2026-12-30: 113 pulls stood in the guild twice): the second log adds
    only the pulls the first lacks. The same pull starts a few seconds apart in the two logs."""
    second = copy.deepcopy(FIXTURES["report_metadata"])
    MockWCL.return_value = _make_wcl_mock()
    _seed_tracked_abilities(db)
    run_ingestion("ABCDEFGH12345678", db)
    kept = db.query(Fight).order_by(Fight.wcl_fight_id).all()
    deaths = db.query(Death).count()

    rpt = second["reportData"]["report"]
    for f in rpt["fights"]:                      # the same raid as the other member's combat log holds it:
        f["startTime"] += 6_000                  # each pull a few seconds later,
        f["endTime"] += 7_000                    # and a second longer
    mythic = [f for f in rpt["fights"] if f.get("difficulty") == 5 and f.get("kill") is not None]
    one_more = copy.deepcopy(mythic[-1])         # a pull the first log lacks: another, a minute on
    one_more["id"] = max(f["id"] for f in rpt["fights"]) + 1
    late = max(f["endTime"] for f in rpt["fights"]) + 60_000
    one_more["startTime"], one_more["endTime"] = late, late + 60_000
    rpt["fights"].append(one_more)
    MockWCL.return_value.fetch_report.return_value = second

    report = run_ingestion("ZZZZZZZZZZZZZZZZ", db)

    assert (report.new_pulls, report.twin_pulls) == (1, len(kept))
    assert db.query(Report).count() == 2 and db.query(Fight).count() == len(kept) + 1
    mine = db.query(Fight).filter(Fight.report_id == report.id).all()
    assert [f.wcl_fight_id for f in mine] == [one_more["id"]]
    assert db.query(Death).count() == deaths      # nothing of the kept pulls stands twice
    again = run_ingestion("ZZZZZZZZZZZZZZZZ", db, update=True)
    assert (again.new_pulls, again.twin_pulls) == (0, len(kept))   # an Update leaves them out again, and says so
    assert db.query(Fight).count() == len(kept) + 1


@patch("app.services.ingestion.WCLClient")
def test_the_doubled_pull_rule_holds_for_every_guild_alike(MockWCL, db):
    """Owner (2026-12-31): the rule is baseline. It is part of the import itself, so it holds for whichever
    guild imports the logs and whichever Warcraft Logs page the logs sit on (the import never looks at
    either), and each guild's database judges it alone: what one guild holds doesn't reach another's."""
    second = copy.deepcopy(FIXTURES["report_metadata"])
    for f in second["reportData"]["report"]["fights"]:   # the same raid, as another member's log holds it
        f["startTime"] += 6_000
        f["endTime"] += 7_000
    other = _another_guild_db()
    _seed_tracked_abilities(other)
    MockWCL.return_value = _make_wcl_mock()
    MockWCL.return_value.fetch_report.return_value = second

    first = run_ingestion("ZZZZZZZZZZZZZZZZ", other)      # that guild imports the other member's log first
    held = other.query(Fight).order_by(Fight.wcl_fight_id).all()
    assert len(held) == 3 and (first.new_pulls, first.twin_pulls) == (3, 0)   # it holds nothing yet: all new

    MockWCL.return_value.fetch_report.return_value = FIXTURES["report_metadata"]
    report = run_ingestion("ABCDEFGH12345678", other)     # then the first member's log of the same raid
    assert (report.new_pulls, report.twin_pulls) == (0, len(held))
    assert other.query(Fight).count() == len(held)        # left out there in the same way
    assert db.query(Report).count() == 0                  # and the first guild's database never came into it


@patch("app.services.ingestion.WCLClient")
def test_deaths_to_a_raid_wipe_mechanic_are_flagged_like_wipe_wipes(MockWCL, db):
    """Unchecked Rage (Ula'tek's enrage) kills are stored but left out of death counts."""
    mock = _make_wcl_mock()
    deaths = copy.deepcopy(mock.fetch_all_deaths.return_value)
    deaths[0]["killingAbilityGameID"] = 1301007
    mock.fetch_all_deaths.return_value = deaths
    MockWCL.return_value = mock
    _seed_tracked_abilities(db)

    run_ingestion("ABCDEFGH12345678", db)

    flagged = db.query(Death).filter(Death.is_wipe_wipe == True).all()
    assert [d.ability_id for d in flagged] == [1301007]
    assert db.query(Death).count() == 5   # still stored, still takes its place in the death order


@patch("app.services.ingestion.WCLClient")
def test_parses_stored_for_kills_and_asked_again_until_wcl_has_ranked_them(MockWCL, db):
    mock = _make_wcl_mock()
    MockWCL.return_value = mock
    _seed_tracked_abilities(db)
    mock.fetch_rankings.return_value = {}           # just uploaded: WCL hasn't ranked the kill yet

    run_ingestion("ABCDEFGH12345678", db)
    assert mock.fetch_rankings.call_args.args[1] == [3]    # the kill only, not the wipes
    assert db.query(KillParse).count() == 0

    raider = db.query(Raider).first()
    mock.fetch_rankings.return_value = {3: {
        raider.name: {"metric": "dps", "parse": 71.5, "ilvl_parse": 65, "amount": 90000, "spec": "Arms"},
        "Not In This Log": {"metric": "dps", "parse": 10, "ilvl_parse": 10, "amount": 1, "spec": None},
    }}
    run_ingestion("ABCDEFGH12345678", db, update=True)     # nothing new, but the unranked kill is asked again
    kp = db.query(KillParse).one()
    assert (kp.raider_id, kp.parse_pct, kp.metric, kp.spec) == (raider.id, 71.5, "dps", "Arms")
    assert kp.fight_id == db.query(Fight).filter(Fight.wcl_fight_id == 3).one().id

    mock.fetch_rankings.reset_mock()
    run_ingestion("ABCDEFGH12345678", db, update=True)
    mock.fetch_rankings.assert_not_called()                # every kill has its parses


@patch("app.services.ingestion.WCLClient")
def test_ignored_bosses_are_not_imported(MockWCL, db):
    """Nymrissa / Kith'ix aren't prog bosses (owner): their pulls aren't stored at all."""
    mock = _make_wcl_mock()
    meta = copy.deepcopy(FIXTURES["report_metadata"])
    fights = meta["reportData"]["report"]["fights"]
    next(f for f in fights if f["id"] == 1)["name"] = "Nymrissa Wavecaller"
    mock.fetch_report.return_value = meta
    MockWCL.return_value = mock
    _seed_tracked_abilities(db)

    run_ingestion("ABCDEFGH12345678", db)

    assert sorted(f.wcl_fight_id for f in db.query(Fight)) == [2, 3]
    assert db.query(Death).join(Fight).filter(Fight.wcl_fight_id == 1).count() == 0


@patch("app.services.ingestion.WCLClient")
def test_one_healing_query_feeds_pots_and_self_healing_defensives(MockWCL, db):
    """Pots and the heal part of defensives come from a single Healing fetch, split by ability."""
    mock = _make_wcl_mock()
    mock.fetch_all_casts.return_value = [{"timestamp": 30000, "type": "cast", "sourceID": 3, "abilityGameID": 45438, "fight": 1}]
    mock.fetch_all_heals.return_value = [
        {"timestamp": 20000, "type": "heal", "sourceID": 2, "abilityGameID": 5512, "fight": 1, "amount": 900},
        {"timestamp": 30500, "type": "heal", "sourceID": 3, "abilityGameID": 45438, "fight": 1, "amount": 1234},
    ]
    MockWCL.return_value = mock
    db.add_all([
        TrackedAbility(ability_id=45438, ability_name="Ice Block", category="defensive_cd", wcl_data_type="cast"),
        TrackedAbility(ability_id=5512, ability_name="Healthstone", category="hp_pot", wcl_data_type="heal"),
    ])
    db.flush()

    run_ingestion("ABCDEFGH12345678", db)

    assert mock.fetch_all_heals.call_count == 1
    assert sorted(mock.fetch_all_heals.call_args.args[2]) == [5512, 45438]
    rows = {r.ability_id: r for r in db.query(CastEvent)}
    assert set(rows) == {5512, 45438}
    assert rows[5512].event_type == "hp_pot" and rows[5512].heal_amount == 900
    assert rows[45438].event_type == "defensive_cd" and rows[45438].heal_amount == 1234
