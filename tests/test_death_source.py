"""Deaths come from WCL death events, not from overkill damage (audit 2026-10-20)."""
import copy
import json
from pathlib import Path
from unittest.mock import patch

from app.models import Death, Raider
from app.services.ingestion import run_ingestion

FIXTURES = json.loads((Path(__file__).parent / "fixtures" / "sample_report.json").read_text())


def _ingest(db, deaths, overkill, damage=()):
    with patch("app.services.ingestion.WCLClient") as cls:
        wcl = cls.return_value
        wcl.fetch_report.return_value = copy.deepcopy(FIXTURES["report_metadata"])
        wcl.fetch_all_deaths.return_value = deaths
        wcl.fetch_overkill_hits.return_value = overkill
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


def test_killing_ability_comes_from_nearest_overkill_hit(db):
    deaths = _ingest(db, deaths=[_death(1, 1, 20_000), _death(1, 2, 20_050)], overkill=[
        {"fight": 1, "targetID": 1, "timestamp": 19_990, "abilityGameID": 111},
        {"fight": 1, "targetID": 2, "timestamp": 15_000, "abilityGameID": 999},   # too early: not this death
        {"fight": 1, "targetID": 2, "timestamp": 20_040, "abilityGameID": 222},
    ])
    assert deaths[("Tankzilla", 1)].ability_id == 111
    assert deaths[("Healbot", 2)].ability_id == 222
