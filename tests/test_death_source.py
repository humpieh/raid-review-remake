"""Deaths come from WCL death events, not from overkill damage (audit 2026-10-20)."""
import copy
import json
from pathlib import Path
from unittest.mock import patch

from app.models import Death, Raider
from app.services.ingestion import run_ingestion

FIXTURES = json.loads((Path(__file__).parent / "fixtures" / "sample_report.json").read_text())


def _ingest(db, deaths, overkill, damage=(), sor=()):
    with patch("app.services.ingestion.WCLClient") as cls:
        wcl = cls.return_value
        wcl.fetch_report.return_value = copy.deepcopy(FIXTURES["report_metadata"])
        wcl.fetch_all_deaths.return_value = deaths
        wcl.fetch_overkill_hits.return_value = overkill
        wcl.fetch_buff_applications.return_value = list(sor)
        wcl.fetch_damage_taken_for_fights.return_value = list(damage)
        wcl.fetch_all_casts.return_value = []
        run_ingestion("ABCDEFGH12345678", db)
    return {(db.get(Raider, d.raider_id).name, d.death_order): d for d in db.query(Death)}


def _death(fight, target, ts):
    return {"fight": fight, "targetID": target, "timestamp": ts, "type": "death"}


def test_death_without_overkill_is_recorded_with_killer_from_last_hit(db):
    # Fixture actors: 1 Tankzilla, 2 Healbot, 3 Dpsmax, 4 Moredps. Ability names from masterData.
    ability = next(iter(FIXTURES["report_metadata"]["reportData"]["report"]["masterData"]["abilities"]))
    deaths = _ingest(db, deaths=[_death(1, 3, 10_000)], overkill=[],
                     damage=[{"fight": 1, "targetID": 3, "timestamp": 9_900, "amount": 5000,
                              "abilityGameID": ability["gameID"]}])
    row = deaths[("Dpsmax", 1)]
    assert row.time_ms == 10_000
    assert row.ability_id == ability["gameID"] and row.ability_name == ability["name"]


def test_survived_overkill_is_not_a_death(db):
    # Cheat Death / Cauterize: overkill damage, but WCL logs no death.
    deaths = _ingest(db, deaths=[], overkill=[
        {"fight": 1, "targetID": 2, "timestamp": 5_000, "abilityGameID": 777, "overkill": 9000}])
    assert deaths == {}


def test_spirit_of_redemption_counts_as_a_death_when_it_procs(db):
    # Healbot (2) procs Spirit of Redemption at 30s: no WCL death at all.
    # Moredps (4) dies normally at 40s -> Healbot's death is stored but doesn't count toward the 2
    # that lose the pull (death_order 0, owner 2026-10-26): Moredps is the 1st.
    deaths = _ingest(db, deaths=[_death(1, 4, 40_000)],
                     overkill=[{"fight": 1, "targetID": 2, "timestamp": 30_000, "abilityGameID": 555}],
                     sor=[{"fight": 1, "targetID": 2, "timestamp": 30_000, "type": "applybuff", "abilityGameID": 27827}])
    assert deaths[("Healbot", 0)].time_ms == 30_000 and deaths[("Healbot", 0)].ability_id == 555
    assert deaths[("Moredps", 1)].time_ms == 40_000


def test_spirit_of_redemption_does_not_count_toward_the_two_deaths(db):
    # SoR at 10s, then Tankzilla 20s, Dpsmax 30s (lost here at the agreed limit 2), Moredps 40s.
    deaths = _ingest(db, deaths=[_death(1, 1, 20_000), _death(1, 3, 30_000), _death(1, 4, 40_000)], overkill=[],
                     sor=[{"fight": 1, "targetID": 2, "timestamp": 10_000, "type": "applybuff", "abilityGameID": 27827}])
    # All stored (up to MAX_DEATH_LIMIT); counts_from = the wipe limit from which each one counts.
    assert {k: d.counts_from for k, d in deaths.items()} == {
        ("Healbot", 0): 1, ("Tankzilla", 1): 1, ("Dpsmax", 2): 2, ("Moredps", 3): 3}


def test_deaths_stored_up_to_the_max_limit(db):
    with patch("app.services.ingestion.MAX_DEATH_LIMIT", 2):
        deaths = _ingest(db, deaths=[_death(1, 1, 20_000), _death(1, 3, 30_000), _death(1, 4, 40_000)], overkill=[],
                         sor=[{"fight": 1, "targetID": 2, "timestamp": 10_000, "type": "applybuff", "abilityGameID": 27827}])
    assert sorted(deaths) == [("Dpsmax", 2), ("Healbot", 0), ("Tankzilla", 1)]


def test_spirit_of_redemption_after_the_second_death_counts_from_limit_3(db):
    deaths = _ingest(db, deaths=[_death(1, 1, 20_000), _death(1, 3, 30_000)], overkill=[],
                     sor=[{"fight": 1, "targetID": 2, "timestamp": 35_000, "type": "applybuff", "abilityGameID": 27827}])
    assert deaths[("Healbot", 0)].counts_from == 3


def test_spirit_of_redemption_after_the_last_stored_death_is_not_stored(db):
    with patch("app.services.ingestion.MAX_DEATH_LIMIT", 2):
        deaths = _ingest(db, deaths=[_death(1, 1, 20_000), _death(1, 3, 30_000)], overkill=[],
                         sor=[{"fight": 1, "targetID": 2, "timestamp": 35_000, "type": "applybuff", "abilityGameID": 27827}])
    assert sorted(deaths) == [("Dpsmax", 2), ("Tankzilla", 1)]


def test_spirit_of_redemption_replaces_the_later_angel_death(db):
    # WCL logs the priest's death when the angel ends (15s later) -> one death, at the proc.
    deaths = _ingest(db, deaths=[_death(1, 2, 45_000)], overkill=[],
                     sor=[{"fight": 1, "targetID": 2, "timestamp": 30_000, "type": "applybuff", "abilityGameID": 27827}])
    assert list(deaths) == [("Healbot", 0)] and deaths[("Healbot", 0)].time_ms == 30_000


def test_killing_ability_comes_from_nearest_overkill_hit(db):
    deaths = _ingest(db, deaths=[_death(1, 1, 20_000), _death(1, 2, 20_050)], overkill=[
        {"fight": 1, "targetID": 1, "timestamp": 19_990, "abilityGameID": 111},
        {"fight": 1, "targetID": 2, "timestamp": 15_000, "abilityGameID": 999},   # too early: not this death
        {"fight": 1, "targetID": 2, "timestamp": 20_040, "abilityGameID": 222},
    ])
    assert deaths[("Tankzilla", 1)].ability_id == 111
    assert deaths[("Healbot", 2)].ability_id == 222
