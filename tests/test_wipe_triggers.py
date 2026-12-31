"""Wipe triggers (app/mechanics.py WIPE_TRIGGERS): a pull lost before its 2nd death, e.g. a viper on
Ula'tek — when, who caused it, and that nothing after that moment counts."""
import copy
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.death_limit import counted_casts, counted_deaths, trigger_counts
from app.mechanics import BLAMED_HIT_GRACE_MS, WIPE_TRIGGERS, PullLoss, cast_trigger_at, mechanic_cutoff, pull_cutoffs, pull_lost
from app.models import CastEvent, Death, Fight, Raider, Report, Tier, TrackedAbility, WipeBlame
from app.services.ingestion import run_ingestion
from app.services.wcl import WCLClient

VIPER = WIPE_TRIGGERS["Ula'tek"][0]
SHELL, CAUSTIC = VIPER.carrier_debuff, VIPER.blame_ability
PHASES = [[1, 0], [2, 200_000], [3, 300_000]]
SPOT = (10.0, 1500.0)                       # where the viper appears (yards)


def _break(who, t):
    return {"type": "removedebuff", "abilityGameID": SHELL, "targetID": who, "timestamp": t}


def _at(who, t, xy):
    """The carrier's egg tick (position) at t, xy in yards."""
    return {"targetID": who, "timestamp": t, "x": round(xy[0] * 100), "y": round(xy[1] * 100)}


def test_viper_in_stage_one_or_two_loses_the_pull_later_ones_dont():
    assert pull_lost(VIPER, (100_000, None), PHASES, [], []) == PullLoss(100_000)
    assert pull_lost(VIPER, (250_000, None), PHASES, [], []) == PullLoss(250_000)
    assert pull_lost(VIPER, (310_000, None), PHASES, [], []) is None     # intermission / Stage Three
    assert pull_lost(VIPER, None, PHASES, [], []) is None                 # no viper


def test_caustic_waves_hatching_the_one_egg_that_ended_blames_its_carrier():
    hit = {"targetID": 7, "timestamp": 99_200, "abilityGameID": CAUSTIC}
    # Egg broke as Caustic Waves hit them, viper hit 0.8 s later: theirs, lost from the break.
    assert pull_lost(VIPER, (100_000, None), PHASES, [_break(7, 99_200)], [hit]) == PullLoss(99_200, "caustic", (7,))
    # Viper hit 0.3 s before the break is logged: still theirs, lost from the first hit.
    assert pull_lost(VIPER, (98_900, None), PHASES, [_break(7, 99_200)], [hit]) == PullLoss(98_900, "caustic", (7,))
    # No Caustic Waves on them: not this rule (and with no positions, cause unknown).
    assert pull_lost(VIPER, (100_000, None), PHASES, [_break(7, 99_200)], []) == PullLoss(100_000)
    # Another egg ended in the window too: can't be sure from timing alone.
    assert pull_lost(VIPER, (100_000, None), PHASES, [_break(7, 99_200), _break(8, 99_500)], [hit]).blamed == ()
    # …unless Caustic Waves hatched that one too: both carriers (owner, 2026-10-27; 10-22 pull 42).
    hit8 = {"targetID": 8, "timestamp": 98_500, "abilityGameID": CAUSTIC}
    assert pull_lost(VIPER, (100_000, None), PHASES, [_break(7, 99_200), _break(8, 98_500)], [hit, hit8]) \
        == PullLoss(98_500, "caustic", (8, 7))


def test_eggs_the_slam_ended_dont_hide_the_one_caustic_waves_hatched():
    # 10-26 pulls 28 and 30: Caustic Waves broke one egg, the slam ended three others in the same 2.5 s.
    hit = {"targetID": 7, "timestamp": 99_215, "abilityGameID": CAUSTIC}
    ends = [_break(7, 99_200)] + [_break(w, 99_500) for w in (8, 9, 10)]
    assert pull_lost(VIPER, (99_300, None), PHASES, ends, [hit], soak_casts=[99_500]) == PullLoss(99_200, "caustic", (7,))
    # Without the slam those are eggs ending too: can't tell from timing.
    assert pull_lost(VIPER, (99_300, None), PHASES, ends, [hit]).blamed == ()


def test_two_eggs_ending_together_where_it_appeared_blames_both():
    ends = [_break(7, 99_000), _break(8, 99_400)]
    pos = [_at(7, 98_700, (11, 1501)), _at(8, 99_300, (9, 1503))]
    assert pull_lost(VIPER, (100_000, SPOT), PHASES, ends, [], pos) == PullLoss(99_000, "collision", (7, 8))
    # Same, at a slam: still a collision (owner, 2026-10-26: two eggs together are a viper, not the soak)…
    assert pull_lost(VIPER, (100_000, SPOT), PHASES, ends, [], pos, soak_casts=[99_400]) == PullLoss(99_000, "collision", (7, 8))
    # …also when the slam ends the other eggs 0.4 s later (10-18 pull 18)…
    later = ends + [_break(9, 99_400), _break(10, 99_400)]
    assert pull_lost(VIPER, (100_000, SPOT), PHASES, later, [], pos, soak_casts=[99_400]).cause == "collision"
    # …but not when more eggs ended at that same moment: the slam ending them all — cause unknown.
    slam = ends + [_break(9, 99_000), _break(10, 99_100)]
    assert pull_lost(VIPER, (100_000, SPOT), PHASES, slam, [], pos, soak_casts=[99_000]) == PullLoss(100_000)
    # A slam ending another egg there after the viper's first hit doesn't spoil it (10-18 pull 18).
    after = ends + [_break(9, 100_300)]
    assert pull_lost(VIPER, (100_000, SPOT), PHASES, after, [], pos + [_at(9, 100_100, (10, 1500))],
                     soak_casts=[100_300]) == PullLoss(99_000, "collision", (7, 8))
    # The two ended 2 s apart: not one collision.
    apart = [_break(7, 97_400), _break(8, 99_400)]
    assert pull_lost(VIPER, (100_000, SPOT), PHASES, apart, [], pos + [_at(7, 97_300, (11, 1501))]) == PullLoss(100_000)


def test_one_egg_ending_alone_where_it_appeared_is_cause_unknown_cut_from_its_end():
    # Owner, 2026-10-27: not "ran out" (eggs last up to 43 s; 10-26 #9 was a wave WCL didn't log): check the VOD.
    got = pull_lost(VIPER, (100_000, SPOT), PHASES, [_break(7, 99_000)], [], [_at(7, 98_800, (12, 1499))])
    assert got == PullLoss(99_000)
    # 20 yd away: not that egg.
    far = pull_lost(VIPER, (100_000, SPOT), PHASES, [_break(7, 99_000)], [], [_at(7, 98_800, (30, 1500))])
    assert far == PullLoss(100_000)
    # At a slam: a solo egg is the soak — cause unknown.
    soak = pull_lost(VIPER, (100_000, SPOT), PHASES, [_break(7, 99_000)], [], [_at(7, 98_800, (12, 1499))],
                     soak_casts=[99_050])
    assert soak == PullLoss(100_000)
    # 4 s before the slam isn't the slam (it ends eggs within 50 ms of its cast; 10-26 pull 25): its egg.
    early = pull_lost(VIPER, (100_000, SPOT), PHASES, [_break(7, 99_000)], [], [_at(7, 98_800, (12, 1499))],
                      soak_casts=[103_000])
    assert early == PullLoss(99_000)


def test_viper_right_after_toxic_incubation_with_no_egg_near_is_a_spawn_left_alive():
    assert pull_lost(VIPER, (86_000, SPOT), PHASES, [], [], [], add_casts=[84_000]) == PullLoss(86_000, "add")
    assert pull_lost(VIPER, (95_000, SPOT), PHASES, [], [], [], add_casts=[84_000]) == PullLoss(95_000)


def test_viper_on_a_clutch_spawn_spot_with_no_egg_near_is_a_clutch_left_alive():
    clutch = VIPER.spawn_spots[2]
    assert pull_lost(VIPER, (230_000, clutch), PHASES, [], []) == PullLoss(230_000, "clutch")
    assert pull_lost(VIPER, (230_000, (clutch[0] + 10, clutch[1])), PHASES, [], []) == PullLoss(230_000)
    # An egg ending there instead: that egg.
    got = pull_lost(VIPER, (230_000, clutch), PHASES, [_break(7, 229_000)], [], [_at(7, 228_800, clutch)])
    assert got == PullLoss(229_000)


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
    a.lost_from_deaths, b.lost_from_deaths = 1, 3     # b's viper came after the 2nd death
    db.add_all([Death(fight_id=f.id, raider_id=raider.id, report_code=rep.wcl_code, death_order=2, time_ms=60_000)
                for f in (a, b, c)])
    db.flush()
    assert pull_cutoffs(db, [a.id, b.id, c.id]) == {a.id: 40_000, b.id: 60_000, c.id: 60_000}
    # Wipe at 3 deaths: no 3rd death, so b is lost to its viper and c isn't cut at all.
    assert pull_cutoffs(db, [a.id, b.id, c.id], limit=3) == {a.id: 40_000, b.id: 90_000}


def test_blamed_players_own_hit_just_after_the_cutoff_counts(db):
    """WCL logs the splash of collided eggs a few ms after the eggs end (lost_at): the blamed players'
    hits then still count, nobody else's, and not when the 2nd death came first."""
    rep, a, b, c, raider = _fights(db)
    other = Raider(name="O")
    db.add(other)
    db.flush()
    a.lost_at_ms, b.lost_at_ms = 40_000, 90_000
    a.lost_from_deaths, b.lost_from_deaths = 1, 3
    db.add_all([WipeBlame(fight_id=a.id, raider_id=raider.id), WipeBlame(fight_id=b.id, raider_id=raider.id),
                Death(fight_id=b.id, raider_id=other.id, report_code=rep.wcl_code, death_order=2, time_ms=60_000)])
    db.flush()
    counts = mechanic_cutoff(db, [a.id, b.id, c.id])
    assert counts(a.id, raider.id, 40_028) and counts(a.id, raider.id, 40_000 + BLAMED_HIT_GRACE_MS)
    assert not counts(a.id, raider.id, 40_000 + BLAMED_HIT_GRACE_MS + 1)
    assert counts(a.id, other.id, 40_000) and not counts(a.id, other.id, 40_028)
    assert not counts(b.id, raider.id, 60_028)          # cut at the 2nd death, not the viper
    assert counts(c.id, raider.id, 10**9)               # no cutoff
    at3 = mechanic_cutoff(db, [a.id, b.id, c.id], limit=3)
    assert at3(b.id, raider.id, 90_000 + BLAMED_HIT_GRACE_MS) and not at3(b.id, other.id, 90_028)   # cut at the viper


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
    mock.fetch_first_hits.return_value = {1: (first_hit_ms, None)}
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
    """Egg hatched at 29.5 s, viper hit at 30 s, 2nd death at 60 s: lost at 29.5 s, on Dpsmax, at every
    wipe limit; defensives and deaths after that don't count."""
    pull1, pull2 = _import_with_viper(MockWCL, db, 29_500, 30_000)
    assert (pull1.lost_at_ms, pull1.lost_to, pull1.lost_cause, pull1.lost_from_deaths) == (29_500, "viper", "caustic", 1)
    assert [db.get(Raider, b.raider_id).name for b in db.query(WipeBlame).filter(WipeBlame.fight_id == pull1.id)] == ["Dpsmax"]
    assert pull2.lost_at_ms is None                       # no viper in pull 2
    for limit in (1, 2, 5):
        casts = db.query(CastEvent).join(Fight).filter(CastEvent.fight_id == pull1.id, counted_casts(limit))
        deaths = db.query(Death).join(Fight).filter(Death.fight_id == pull1.id, counted_deaths(limit))
        assert casts.count() == 0 and deaths.count() == 0   # casts at 30-40 s, deaths from 50 s: after it
        assert pull_cutoffs(db, [pull1.id], limit)[pull1.id] == 29_500
    assert db.query(CastEvent).filter(CastEvent.fight_id == pull1.id).count() > 0   # stored, cut when counted


def test_first_hits_ask_one_event_per_fight_and_actor():
    client = WCLClient("id", "secret", user_token="tok")
    seen = []

    def fake_query(gql, variables, cache_report=None):
        n = sum(1 for k in variables if k.startswith("targetId"))
        seen.append(n)
        assert "limit: 1" in gql
        report = {f"q{i}": {"data": [{"timestamp": 1000 * variables[f"fightIds_{i}"][0] + variables[f"targetId_{i}"],
                                       "x": 150, "y": -200}]}
                  for i in range(n)} if n > 1 else {"events": {"data": []}}
        return {"reportData": {"report": report}}

    with patch.object(client, "query", side_effect=fake_query):
        assert client.fetch_first_hits("CODE", [1, 2], [60, 61]) == {1: (1060, (1.5, -2.0)), 2: (2060, (1.5, -2.0))}
    assert seen == [4]    # 2 fights x 2 viper actors, one request


def test_the_pages_data_says_who_caused_lost_pulls(db):
    from datetime import datetime
    from fastapi.testclient import TestClient
    from app.database import get_db
    from app.main import app
    from app.models import FightPlayer
    rep, a, b, c, raider = _fights(db)
    rep.report_date = datetime(2026, 10, 22)
    a.lost_at_ms, a.lost_to, a.lost_cause, a.lost_from_deaths = 120_000, "viper", "collision", 3   # after 2 deaths
    b.lost_at_ms, b.lost_to, b.lost_cause = 90_000, "viper", "add"     # known cause, nobody blamed
    c.lost_at_ms, c.lost_to = 80_000, "viper"                          # cause unknown
    db.add(WipeBlame(fight_id=a.id, raider_id=raider.id))
    db.add_all([FightPlayer(fight_id=f.id, raider_id=raider.id, role="dps") for f in (a, b, c)])
    db.commit()
    app.dependency_overrides[get_db] = lambda: db
    try:
        client = TestClient(app, cookies={"rr_deaths": "3"})   # wipe at 3 deaths: a counts
        stats = client.get("/api/dashboard", params={"tier_id": rep.tier_id}).json()["s"]
        section = client.get("/api/bosses", params={"tier_id": rep.tier_id, "boss": "Ula'tek"}).json()["sections"][0]
        got = client.get(f"/api/raiders/{raider.id}", params={"tier_id": rep.tier_id})
        assert got.status_code == 200, f"{got.url} -> {got.text[:200]}"
        raider_json = got.json()
        at_2 = TestClient(app).get("/api/dashboard", params={"tier_id": rep.tier_id}).json()["s"]
    finally:
        app.dependency_overrides.clear()
    assert stats["wipes_caused"] == {str(raider.id): 1}
    assert at_2["wipes_caused"] == {}                     # the agreed 2: a was lost to its 2nd death
    assert section["lost_triggers"] == ["Viper spawned"]
    lost = {l["fight_id"]: (l["trigger"], l["cause"], [r["name"] for r in l["raiders"]]) for l in section["lost_pulls"]}
    assert lost == {a.id: ("Viper spawned", "their eggs collided", [raider.name]),     # the player blamed for it
                    b.id: ("Viper spawned", "a Blightscale Spawn was still alive at Toxic Incubation", []),
                    c.id: ("Viper spawned", None, [])}                                  # cause unknown: check the VOD
    assert raider_json["boss_summary"][0]["boss_name"] == "Ula'tek" and raider_json["boss_summary"][0]["caused"] == 1


@patch("app.services.ingestion.WCLClient")
def test_close_call_is_judged_at_the_eggs_end(MockWCL, db):
    """Egg hatched at 59.5 s, the 2nd death at 60 s, the viper's first hit at 60.2 s: judged at the egg's
    end (owner, 2026-10-30), so the viper lost the pull from the 2nd death on, cut at 59.5 s, on Dpsmax.
    Raising the limit never counts fewer deaths."""
    pull1, _ = _import_with_viper(MockWCL, db, 59_500, 60_200)
    assert (pull1.lost_at_ms, pull1.lost_from_deaths) == (59_500, 2)
    assert db.query(Fight).filter(trigger_counts(1)).count() == 0 and db.query(Fight).filter(trigger_counts(2)).count() == 1
    counted = lambda limit: sorted(d.death_order for d in db.query(Death).join(Fight)
                                   .filter(Death.fight_id == pull1.id, counted_deaths(limit)))
    assert counted(1) == [1] and counted(2) == [1] and counted(5) == [1]
    assert pull_cutoffs(db, [pull1.id], 1)[pull1.id] < 59_500 and pull_cutoffs(db, [pull1.id], 2)[pull1.id] == 59_500
    assert [db.get(Raider, b.raider_id).name for b in db.query(WipeBlame).filter(WipeBlame.fight_id == pull1.id)] == ["Dpsmax"]


WARDEN = next(t for t in WIPE_TRIGGERS["Ula'tek"] if t.key == "warden")


def test_warden_second_writhing_gestation_loses_the_pull():
    """Both Wardens share an actor id (told apart by instance): each casts once at the start of Stage Two
    (every kill does); the one still alive finishing a 2nd cast is the moment the pull is lost."""
    cast = lambda t, inst, typ="cast": {"type": typ, "abilityGameID": WARDEN.cast_id, "sourceID": 107,
                                        "sourceInstance": inst, "timestamp": t}
    first_casts = [cast(184_000, 1), cast(184_000, 2), cast(181_000, 1, "begincast")]
    assert cast_trigger_at(WARDEN, first_casts, {107}) is None
    assert cast_trigger_at(WARDEN, first_casts + [cast(226_000, 2, "begincast"), cast(229_000, 2)], {107}) == 229_000
    assert cast_trigger_at(WARDEN, first_casts + [cast(229_000, 2)], {999}) is None   # someone else's actor


def test_eternal_nightfall_finishing_loses_the_pull():
    """Owner (2026-12-31): Malacrass's first finished Eternal Nightfall loses the pull; nobody is blamed."""
    nightfall = next(t for t in WIPE_TRIGGERS["The Coiled Altar"] if t.key == "nightfall")
    cast = lambda t, who, kind="cast": {"timestamp": t, "sourceID": who, "abilityGameID": 1286918, "type": kind}
    assert (nightfall.npc_game_id, nightfall.cast_id, nightfall.nth_cast, nightfall.label) == (
        259854, 1286918, 1, "Eternal Nightfall went off")
    assert not nightfall.mechanic and nightfall.causes == {"cast": "its shield wasn't broken in time and the cast finished"}
    assert cast_trigger_at(nightfall, [cast(10_000, 7, "begincast")], {7}) is None            # begun, not finished
    assert cast_trigger_at(nightfall, [cast(10_000, 7, "begincast"), cast(248_000, 7)], {7}) == 248_000
    assert cast_trigger_at(nightfall, [cast(248_000, 9)], {7}) is None                       # another NPC's cast
    assert pull_lost(WARDEN, (229_000, None), [[1, 0], [2, 174_000]], [], []) == PullLoss(229_000)
    assert pull_lost(WARDEN, (330_000, None), [[1, 0], [2, 174_000], [3, 319_000]], [], []) is None


def test_venom_landing_on_the_carrier_as_their_egg_ended_blames_them():
    # 10-18 pull 36: Deadly Venom (the pool around the platform) 49 ms before Mirelle's egg ended.
    venom = {"type": "applydebuff", "abilityGameID": VIPER.break_debuff, "targetID": 7, "timestamp": 99_408}
    got = pull_lost(VIPER, (100_000, SPOT), PHASES, [_break(7, 99_457)], [], [_at(7, 98_700, (25, 1500))],
                    break_events=[venom])
    assert got == PullLoss(99_457, "venom", (7,))


def test_a_viper_nobody_hit_for_5_s_is_still_the_waves_hatch():
    # 10-22 pull 30: Caustic Waves hatched Alderan's egg 5.2 s before anyone hit the viper; no other egg ended.
    hit = {"targetID": 7, "timestamp": 94_801, "abilityGameID": CAUSTIC}
    assert pull_lost(VIPER, (100_000, SPOT), PHASES, [_break(7, 94_800)], [hit]) == PullLoss(94_800, "caustic", (7,))
    # Not when it ended longer ago, or another egg ended in between.
    assert pull_lost(VIPER, (100_000, SPOT), PHASES, [_break(7, 93_000)], [{**hit, "timestamp": 93_001}]).cause is None
    assert pull_lost(VIPER, (100_000, None), PHASES, [_break(7, 94_800), _break(8, 97_000)], [hit]).blamed == ()


def test_two_eggs_together_away_from_a_slam_collide_whatever_ends_elsewhere():
    # 10-25 pull 27 (Stage Two, no slam): eggs ending at that moment 200 yd away don't make it a slam.
    ends = [_break(7, 99_000), _break(8, 99_270), _break(9, 99_030), _break(10, 99_040)]
    pos = [_at(7, 98_700, (11, 1501)), _at(8, 99_100, (9, 1503)), _at(9, 98_900, (210, 1500)), _at(10, 98_900, (215, 1500))]
    assert pull_lost(VIPER, (100_000, SPOT), PHASES, ends, [], pos) == PullLoss(99_000, "collision", (7, 8))


def test_viper_where_a_spawn_stood_is_its_egg_left_on_the_ground():
    # 10-22 pulls 7, 13, 18: the viper appears exactly where a Blightscale Spawn (an egg at 1 HP) was.
    spawn = {"targetID": 60, "targetInstance": 3, "timestamp": 97_000, "x": 1000, "y": 150000, "hitPoints": 1}
    other = {"targetID": 60, "targetInstance": 4, "timestamp": 98_000, "x": 3000, "y": 150000, "hitPoints": 1}
    assert pull_lost(VIPER, (100_000, SPOT), PHASES, [], [], add_positions=[spawn, other]) == PullLoss(100_000, "spawn-egg")
    # 1.4 yd off isn't it (10-18 pull 3: that egg was still being hit after the viper appeared).
    off = {**spawn, "x": 1140}
    assert pull_lost(VIPER, (100_000, SPOT), PHASES, [], [], add_positions=[off]) == PullLoss(100_000)


def test_vipers_together_are_each_judged_and_merged():
    """Owner, 2026-10-27 (10-18 #29): several vipers at once -> every proven cause blamed, causes joined."""
    from app.mechanics import PullLoss, cause_text, merge_losses
    t = WIPE_TRIGGERS["Ula'tek"][0]
    m = merge_losses([PullLoss(37_122, "add"), PullLoss(37_225), PullLoss(36_909, "collision", (5, 6)), None])
    assert m == PullLoss(36_909, "add,unknown,collision", (5, 6))
    assert cause_text(t, m.cause) == ("a Blightscale Spawn was still alive at Toxic Incubation; cause unknown, check VOD; "
                                      "their eggs collided")
    assert merge_losses([PullLoss(1_000), PullLoss(1_200)]) == PullLoss(1_000, None, ())
    assert merge_losses([None]) is None
