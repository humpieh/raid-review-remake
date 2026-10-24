"""Improve tab, milestone 2: uptimes, energy, cooldowns from the top players' logs, per-phase windows and
the better / worse / different verdicts."""
import json

from app.rotation import compare_rotation, cooldown_rows, energy_stats, infer_cooldowns, intervals_up, window_from_json
from app.services.improve_rotation import phase_windows


def ev(t, kind, aid=1, target=9, inst=0):
    return {"timestamp": t, "type": kind, "abilityGameID": aid, "targetID": target, "targetInstance": inst}


def test_uptime_unites_targets_and_clips_to_the_window():
    events = [ev(0, "applydebuff", target=1), ev(40, "removedebuff", target=1),      # on target 1: 0-40
              ev(30, "applydebuff", target=2), ev(70, "removedebuff", target=2),     # target 2: 30-70 (overlaps)
              ev(5, "refreshdebuff", aid=2), ev(50, "removedebuff", aid=2),          # up before the log saw it
              ev(80, "applydebuff", aid=3)]                                           # still up at the end
    assert intervals_up(events, (10, 100)) == {1: 60, 2: 40, 3: 20}
    assert intervals_up(events, (10, 100), keep=lambda e: e["targetID"] == 1) == {1: 30}
    # per_target: the best single target (DoT uptime on the boss it was kept on), not united over targets.
    assert intervals_up(events, (10, 100), per_target=True)[1] == 40


def test_energy_average_and_share_capped():
    casts = [{"timestamp": t, "classResources": [{"type": 3, "amount": a, "max": 100}]} for t, a in ((1, 40), (2, 96), (3, 100), (9, 0))]
    assert energy_stats(casts, (0, 5)) == {"avg": 236 / 3, "capped": 2 / 3}
    assert energy_stats([], (0, 5)) == {}


def test_cooldowns_are_read_from_the_top_players_logs():
    refs = [{7: [0, 61_000, 125_000], 8: [0, 2_000, 4_000], 9: [0, 90_000]} for _ in range(4)] + [{7: [0, 60_000]}]
    assert infer_cooldowns(refs) == {7: 61_000, 9: 90_000}     # 8 is spammed; 9: 4 of 5 players (>= 60%)


def window(ms=100_000, active=95_000, casts=None, buffs=None, dots=None, damage=10_000_000, boss=6_000_000, energy=None):
    return {"ms": ms, "active_ms": active, "casts": casts or {}, "damage": damage, "boss_damage": boss,
            "buffs": buffs or {}, "dots": dots or {}, "energy": energy or {}}


def test_verdicts_follow_the_right_direction_and_hide_spread_top_players():
    refs = [window(active=95_000 + i * 500, casts={5: 30 + i}, dots={11: 90_000 + i * 500}, buffs={12: 5_000 * (i % 2)})
            for i in range(10)]
    mine = [window(active=80_000, casts={5: 50}, dots={11: 60_000}, buffs={12: 0})] * 3
    got = compare_rotation(mine, refs, {5: "Mutilate", 11: "Rupture", 12: "Proc"})
    rows = {r["label"]: r for sec in got["rows"].values() for r in sec}
    assert rows["Active time"]["verdict"] == "worse"
    assert rows["Rupture"]["kind"] == "dots" and rows["Rupture"]["verdict"] == "worse"
    assert rows["Mutilate"]["verdict"] == "different"                                     # casts per minute: no direction
    assert "Proc" not in rows                                                             # up < 20% for top players
    assert got["findings"][0]["verdict"] == "worse"
    spread = [window(active=a) for a in (30_000, 50_000, 70_000, 90_000, 99_000, 40_000)]
    assert {r["label"]: r for r in compare_rotation(mine, spread, {})["rows"]["overall"]}["Active time"]["verdict"] == "spread"


def test_tiny_differences_from_very_consistent_top_players_are_normal():
    refs = [window(dots={11: 97_000 + 100 * i}) for i in range(10)]                     # 97.0-97.9% up
    rows = compare_rotation([window(dots={11: 96_000})] * 3, refs, {11: "Rupture"})["rows"]["dots"]
    assert rows[0]["verdict"] == "normal"                                                 # 1 point below: not a verdict
    rows = compare_rotation([window(dots={11: 90_000})] * 3, refs, {11: "Rupture"})["rows"]["dots"]
    assert rows[0]["verdict"] == "worse"


def test_abilities_with_the_same_name_count_as_one_press():
    # One Mutilate press logs a cast per weapon (two spell ids): 10 presses, not 20.
    refs = [window(casts={5: 10, 6: 10}) for _ in range(10)]
    rows = compare_rotation([window(casts={5: 10, 6: 10})] * 3, refs, {5: "Mutilate", 6: "Mutilate"})["rows"]["abilities"]
    assert [(r["label"], round(r["mine"], 1), r["verdict"]) for r in rows] == [("Mutilate", 6.0, "normal")]


def test_cooldowns_are_judged_over_the_whole_pull_against_the_same_length_of_kill():
    pulls = [{"ms": 125_000, "casts": {7: 1}}] * 3                                        # 1 of 3 possible (60 s cooldown)
    refs = [{"start": 0, "cast_times": {7: [1_000, 62_000, 124_000, 400_000]}} for _ in range(8)]   # 3 in the first 125 s
    rows = cooldown_rows(pulls, refs, {7: 60_000}, {7: "Deathmark"})
    assert (rows[0]["label"], round(rows[0]["mine"]), round(rows[0]["median"]), rows[0]["verdict"]) == ("Deathmark", 33, 100, "worse")


def test_short_windows_and_too_few_pulls_or_references_give_nothing():
    assert compare_rotation([window(ms=10_000)] * 3, [window()] * 10, {}) == {}
    assert compare_rotation([window()] * 2, [window()] * 10, {}) == {}
    assert compare_rotation([window()] * 3, [window()] * 3, {}) == {}


def test_phase_windows_and_json_round_trip():
    assert phase_windows([[1, 100], [2, 400], [3, 900]], 100, 700) == [(1, 100, 400), (2, 400, 700)]
    assert phase_windows([], 100, 700) == [(1, 100, 700)]
    w = window_from_json(json.loads(json.dumps(window(casts={7: 2}, dots={11: 5}))))
    assert w["casts"] == {7: 2} and w["dots"] == {11: 5}
