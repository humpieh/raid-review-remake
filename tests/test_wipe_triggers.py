"""Wipe triggers (app/mechanics.py WIPE_TRIGGERS): a pull lost before its 2nd death, e.g. a viper on
Ula'tek — when, who caused it, and that nothing after that moment counts."""
import copy
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.mechanics import WIPE_TRIGGERS, pull_cutoffs, pull_lost
from app.models import CastEvent, Death, Fight, Raider, Report, Tier, TrackedAbility
from app.services.ingestion import run_ingestion
from app.services.wcl import WCLClient

VIPER = WIPE_TRIGGERS["Ula'tek"][0]
SHELL, CAUSTIC = VIPER.carrier_debuff, VIPER.blame_ability
PHASES = [[1, 0], [2, 200_000], [3, 300_000]]


def _break(who, t):
    return {"type": "removedebuff", "abilityGameID": SHELL, "targetID": who, "timestamp": t}


def test_viper_in_stage_one_or_two_loses_the_pull_later_ones_dont():
    assert pull_lost(VIPER, 100_000, PHASES, [], []) == (100_000, None, None)
    assert pull_lost(VIPER, 250_000, PHASES, [], []) == (250_000, None, None)
    assert pull_lost(VIPER, 310_000, PHASES, [], []) is None     # intermission / Stage Three
    assert pull_lost(VIPER, None, PHASES, [], []) is None        # no viper


def test_blame_only_for_caustic_waves_hatching_the_one_broken_egg():
    hit = {"targetID": 7, "timestamp": 99_200, "abilityGameID": CAUSTIC}
    # The carrier's egg broke as Caustic Waves hit them, the viper was hit 0.8 s later: theirs.
    # Lost from the break (so that hit still counts as a mechanic hit).
    assert pull_lost(VIPER, 100_000, PHASES, [_break(7, 99_200)], [hit]) == (99_200, 7, VIPER.blame_detail)
    # Viper hit 0.3 s before the break is logged: still theirs, lost from the first hit.
    assert pull_lost(VIPER, 98_900, PHASES, [_break(7, 99_200)], [hit])[:2] == (98_900, 7)
    # Egg broke without Caustic Waves on them: cause unknown.
    assert pull_lost(VIPER, 100_000, PHASES, [_break(7, 99_200)], []) == (100_000, None, None)
    # Another egg ended in the window too (even with no hit on it): can't be sure whose viper it is.
    two = [_break(7, 99_200), _break(8, 99_500)]
    assert pull_lost(VIPER, 100_000, PHASES, two, [hit]) == (100_000, None, None)
    # A break 3 s before the first hit is too early to be this viper's.
    assert pull_lost(VIPER, 100_000, PHASES, [_break(7, 97_000)], [{**hit, "timestamp": 97_000}])[1] is None


def _fights(db):
    tier = Tier(name="Zone", wcl_zone_id=1, is_current=True)
    db.add(tier)
    db.flush()
    rep = Report(wcl_code="W" * 16, tier_id=tier.id)
    db.add(rep)
    db.flush()
    a, b, c = (Fight(report_id=rep.id, wcl_fight_id=i, boss_name="Ula'tek") for i in (1, 2, 3))
    raider = Raider(name="R")
    db.add_all([a, b, c, raider])
    db.flush()
    return rep, a, b, c, raider


def test_pull_cutoff_is_the_2nd_death_or_the_trigger_whichever_came_first(db):
    rep, a, b, c, raider = _fights(db)
    a.lost_at_ms, b.lost_at_ms = 40_000, 90_000
    db.add_all([Death(fight_id=f.id, raider_id=raider.id, report_code=rep.wcl_code, death_order=2, time_ms=60_000)
                for f in (a, b, c)])
    db.flush()
    assert pull_cutoffs(db, [a.id, b.id, c.id]) == {a.id: 40_000, b.id: 60_000, c.id: 60_000}


FIXTURES = json.loads((Path(__file__).parent / "fixtures" / "sample_report.json").read_text())


def _import_with_viper(MockWCL, db, break_ms, first_hit_ms):
    """Ula'tek pull 1 (2nd death at 60 s): Dpsmax's egg hatched by Caustic Waves at break_ms, the
    viper first hit at first_hit_ms."""
    report = copy.deepcopy(FIXTURES["report_metadata"])
    rpt = report["reportData"]["report"]
    for f in rpt["fights"]:
        f["name"] = "Ula'tek"
    rpt["fights"][0]["phaseTransitions"] = [{"id": 1, "startTime": 1000}, {"id": 2, "startTime": 150_000}]
    rpt["masterData"]["actors"].append({"id": 6, "gameID": VIPER.npc_game_id, "name": "Blightscale Viper", "type": "NPC"})
    events_for = {
        SHELL: [_break(3, break_ms) | {"fight": 1}],
        CAUSTIC: [{"fight": 1, "targetID": 3, "timestamp": break_ms - 50, "abilityGameID": CAUSTIC, "type": "damage", "amount": 1}],
    }
    pick = lambda code, fids, ids: [e for i in ids for e in events_for.get(i, [])]
    mock = MagicMock()
    mock.fetch_report.return_value = report
    mock.fetch_all_deaths.return_value = FIXTURES["deaths_all_fights"]["reportData"]["report"]["events"]["data"]
    mock.fetch_all_casts.return_value = FIXTURES["casts_all_fights"]["reportData"]["report"]["events"]["data"]
    mock.fetch_first_hits.return_value = {1: first_hit_ms}
    mock.fetch_debuff_events.side_effect = pick
    mock.fetch_damage_taken_by_ability.side_effect = pick
    mock.fetch_debuff_applications.side_effect = pick
    MockWCL.return_value = mock
    db.add_all([TrackedAbility(ability_id=i, ability_name=n, category="defensive_cd")
                for i, n in ((45438, "Ice Block"), (642, "Divine Shield"), (31224, "Cloak of Shadows"))])
    db.flush()

    run_ingestion("ABCDEFGH12345678", db)
    return [db.query(Fight).filter(Fight.wcl_fight_id == i).one() for i in (1, 2)]


@patch("app.services.ingestion.WCLClient")
def test_import_cuts_the_pull_at_the_viper(MockWCL, db):
    """Egg hatched at 29.5 s, viper hit at 30 s, 2nd death at 60 s: lost at 29.5 s, on Dpsmax; defensives
    after that are dropped and the deaths after it leave the death counts."""
    pull1, pull2 = _import_with_viper(MockWCL, db, 29_500, 30_000)
    assert (pull1.lost_at_ms, pull1.lost_to, pull1.lost_detail) == (29_500, "viper", VIPER.blame_detail)
    assert db.get(Raider, pull1.lost_by_raider_id).name == "Dpsmax"
    assert pull2.lost_at_ms is None                       # no viper in pull 2
    assert db.query(CastEvent).filter(CastEvent.fight_id == pull1.id).count() == 0   # casts at 30-40 s: after it
    assert all(d.is_wipe_wipe for d in db.query(Death).filter(Death.fight_id == pull1.id))
    assert pull_cutoffs(db, [pull1.id])[pull1.id] == 29_500


def test_first_hits_ask_one_event_per_fight_and_actor():
    client = WCLClient("id", "secret", user_token="tok")
    seen = []

    def fake_query(gql, variables, cache_report=None):
        n = sum(1 for k in variables if k.startswith("targetId"))
        seen.append(n)
        assert "limit: 1" in gql
        report = {f"q{i}": {"data": [{"timestamp": 1000 * variables[f"fightIds_{i}"][0] + variables[f"targetId_{i}"]}]}
                  for i in range(n)} if n > 1 else {"events": {"data": []}}
        return {"reportData": {"report": report}}

    with patch.object(client, "query", side_effect=fake_query):
        assert client.fetch_first_hits("CODE", [1, 2], [60, 61]) == {1: 1060, 2: 2060}
    assert seen == [4]    # 2 fights x 2 viper actors, one request


def test_pages_show_who_caused_lost_pulls(db):
    from datetime import datetime
    from fastapi.testclient import TestClient
    from app.database import get_db
    from app.main import app
    from app.models import FightPlayer
    rep, a, b, c, raider = _fights(db)
    rep.report_date = datetime(2026, 10, 22)
    a.lost_at_ms, a.lost_to, a.lost_by_raider_id, a.lost_detail = 120_000, "viper", raider.id, VIPER.blame_detail
    b.lost_at_ms, b.lost_to = 90_000, "viper"          # cause unknown
    db.add_all([FightPlayer(fight_id=f.id, raider_id=raider.id, role="dps") for f in (a, b, c)])
    db.commit()
    app.dependency_overrides[get_db] = lambda: db
    try:
        stats = TestClient(app).get("/dashboard/stats", params={"tier_id": rep.tier_id}).json()["stats"]
        page = TestClient(app).get("/bosses", params={"tier_id": rep.tier_id, "boss": "Ula'tek"}).text
        raider_page = TestClient(app).get(f"/raiders/{raider.id}", params={"tier_id": rep.tier_id}).text
    finally:
        app.dependency_overrides.clear()
    assert stats["wipes_caused"] == {str(raider.id): 1}
    assert "Lost before the 2nd death" in page and "Cause unknown" in page and "Viper spawned" in page
    assert 'data-total-caused="1"' in raider_page


@patch("app.services.ingestion.WCLClient")
def test_close_call_is_judged_by_the_vipers_first_hit(MockWCL, db):
    """Egg hatched at 59.5 s but the viper first hit at 60.2 s, after the 2nd death (60 s): the deaths
    lost the pull (owner, 2026-10-24) — no blame, and both deaths still count."""
    pull1, _ = _import_with_viper(MockWCL, db, 59_500, 60_200)
    assert pull1.lost_at_ms is None and pull1.lost_by_raider_id is None
    assert not any(d.is_wipe_wipe for d in db.query(Death).filter(Death.fight_id == pull1.id))
