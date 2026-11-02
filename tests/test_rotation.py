"""Improve tab, milestone 2: uptimes, energy, cooldowns from the top players' logs, per-phase windows and
the better / worse / different verdicts."""
import json

from app.rotation import am_compare, am_stats, buff_spans, compare_rotation, cooldown_rows, energy_stats, infer_cooldowns, intervals_up, window_from_json
from app.services.improve_rotation import own_death_cut, phase_windows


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


def cast(t, aid, energy=None):
    return {"timestamp": t, "abilityGameID": aid, "classResources": [{"type": 3, "amount": energy, "max": 100}] if energy is not None else []}


def test_cooldown_windows_use_the_aura_else_ten_seconds_after_the_cast():
    from app.rotation import cd_window_stats
    # Deathmark (1) leaves its debuff 10-30 s; Kingsbane (2) leaves none -> 15-25 s; pressed with Deathmark up.
    casts = [cast(10_000, 1, energy=90), cast(15_000, 2, energy=40), cast(12_000, 5), cast(20_000, 5), cast(40_000, 5, energy=100)]
    st = cd_window_stats(casts, {1: [(10_000, 30_000)]}, {1: 120_000, 2: 60_000}, {}, (0, 60_000))
    assert st["in_ms"] == 20_000                                    # 10-30 s (Kingsbane's 15-25 s is inside it)
    assert st["in_casts"] == {1: 1, 2: 1, 5: 2} and st["out_casts"] == {5: 1}
    assert st["pool"] == {1: [90], 2: [40]}
    assert st["stacked"][2] == {"presses": 1, 1: 1} and st["stacked"][1] == {"presses": 1}


def test_cooldown_window_comparison_shows_inside_and_outside_rates_and_stacking():
    from app.rotation import cd_window_compare
    ref = {"ms": 120_000, "in_ms": 30_000, "in_casts": {5: 10, 2: 1}, "out_casts": {5: 10}, "capped_in": 0.0,
           "pool": {1: [90]}, "stacked": {2: {"presses": 1, 1: 1}, 1: {"presses": 1}}}
    me = {**ref, "in_casts": {5: 3, 2: 1}, "pool": {1: [40]}, "stacked": {2: {"presses": 1}, 1: {"presses": 1}}}
    got = cd_window_compare([me] * 3, [dict(ref, in_ms=30_000 + i * 100) for i in range(8)], {1: 120_000, 2: 60_000},
                            {1: "Deathmark", 2: "Kingsbane", 5: "Envenom"})
    env = got["abilities"][0]
    assert env["label"] == "Envenom" and round(env["inside"]["mine"]) == 6 and env["verdict"] == "different"
    assert got["pool"][0]["label"] == "Deathmark" and got["pool"][0]["verdict"] == "different"
    assert got["stacked"][0]["label"] == "Kingsbane pressed while Deathmark is up" and got["stacked"][0]["mine"] == 0


def hit(t, aid, target, amount=100):
    return {"timestamp": t, "abilityGameID": aid, "targetID": target, "amount": amount}


def test_big_raid_hits_are_bursts_on_most_of_the_raid():
    from app.rotation import big_raid_hits
    players = set(range(10))
    taken = ([hit(40_000 + 100 * p, 7, p) for p in range(8)]                       # 8 of 10 at once: a big hit
             + [hit(44_000 + 100 * p, 7, p) for p in range(8)]                     # 4 s later: same event
             + [hit(90_000 + 100 * p, 7, p) for p in range(8)]                     # 46 s later: a new one
             + [hit(t, 8, p) for t in range(0, 120_000, 3_000) for p in range(10)]  # constant pulses all fight: not one
             + [hit(60_000 + 100 * p, 9, p) for p in range(5)]                     # only half the raid
             + [hit(70_000 + 100 * p, 66, p) for p in range(10)])                  # skipped (the enrage)
    assert big_raid_hits(taken, players, 0, 120_000, skip={66}) == [(7, 40_000), (7, 90_000)]


def test_ramp_counts_hots_out_casts_before_cooldowns_and_mana():
    from app.rotation import active_counts, mana_stats, ramp_stats
    buffs = [{"timestamp": 30_000 + i, "type": "applybuff", "abilityGameID": 774, "targetID": i} for i in range(5)] + \
            [{"timestamp": 35_000, "type": "removebuff", "abilityGameID": 774, "targetID": 0}]
    casts = [{"timestamp": t, "abilityGameID": a, "classResources": [{"type": 0, "amount": m, "max": 100, "cost": 5}]}
             for t, a, m in ((30_000, 774, 90), (38_000, 33891, 80), (43_000, 197721, 60), (60_000, 774, 50))]
    hots = active_counts(buffs, [40_000])
    assert hots == {40_000: {774: 4}}
    (r,) = ramp_stats(casts, hots, {33891: 180_000, 197721: 90_000}, [(1, 40_000)])
    assert r["casts"] == {774: 1, 33891: 1} and r["hots"] == {774: 4} and r["cds"] == [33891, 197721] and r["mana"] == 80
    assert mana_stats(casts, (0, 60_000)) == {"avg_pct": 70.0, "spent_per_min": 20.0}


def test_ramp_comparison_judges_hots_out_and_shows_ramp_casts():
    from app.rotation import ramp_compare
    me = [{"hit": 1, "casts": {774: 1}, "hots": {774: 3}, "cds": [], "mana": 50}] * 4
    refs = [[{"hit": 1, "casts": {774: 5}, "hots": {774: 12 + i}, "cds": [33891], "mana": 70}] for i in range(6)]
    (got,) = ramp_compare(me, refs, {1: "Spectral Coils", 774: "Rejuvenation", 33891: "Incarnation"}, {33891: 180_000})
    rows = {x["label"]: x for x in got["rows"]}
    assert got["label"] == "Spectral Coils" and got["mine_hits"] == 4 and got["refs"] == 6
    assert rows["HoTs / shields out at impact"]["verdict"] == "worse"
    assert rows["Rejuvenation cast in the 15 s before"]["verdict"] == "different"
    assert rows["Incarnation used for it"]["mine"] == 0 and rows["Incarnation used for it"]["median"] == 100


def test_dot_drops_are_shown_where_the_top_players_keep_it_up():
    from app.rotation import dot_drop_compare, dot_gaps
    units = {9: (100, "Boss"), 7: (200, "Add")}
    def pull(drop_at=None, add=False):
        evs = [ev(1_000, "applydebuff")] + ([ev(30_000, "applydebuff", target=7)] if add else [])
        if drop_at:
            evs += [ev(drop_at, "removedebuff"), ev(drop_at + 15_000, "applydebuff")]
        return dot_gaps(evs, [cast(t, 1) for t in (1_000, 25_000)], units, (0, 90_000))
    blip = dot_gaps([ev(1_000, "applydebuff"), ev(40_000, "removedebuff"), ev(41_000, "applydebuff")], [], units, (0, 90_000))
    assert blip["dots"]["1:100"]["gaps"] == []                     # down < 3 s: a refresh, not a drop
    assert "1:200" not in pull(add=True)["dots"]                     # the add spawned after 20 s: not a boss unit
    mine = [pull(35_000) for _ in range(3)] + [pull()]
    refs = [pull() for _ in range(4)]
    (d,) = dot_drop_compare(mine, refs, {1: "Rupture"})
    assert (d["label"], d["target"]) == ("Rupture", "Boss")
    (r,) = d["drops"]
    assert (r["drop_s"], r["back_s"], r["mine"], r["of"], r["top"]) == (35, 50, 3, 4, 0)
    assert r["refresh"]["median"] == 25
    assert dot_drop_compare(mine, refs, {1: "Rupture"}, skip={1}) == []        # a cooldown DoT drops by design
    assert dot_drop_compare(mine, mine, {1: "Rupture"}) == []                  # the top players drop it there too


def test_active_mitigation_counts_only_while_tanking_and_buffs_up_from_the_pull():
    me = 5
    buff = lambda t, kind: {**ev(t, kind, aid=132403, target=me), "sourceID": me}
    # Up from before the pull (first seen as a remove), off 10-20 s, on again 20-40 s.
    buffs = [buff(10_000, "removebuff"), buff(20_000, "applybuff"), buff(40_000, "removebuff")]
    assert buff_spans(buffs, (0, 60_000))[132403] == [(0, 10_000), (20_000, 40_000)]
    swing = lambda t: {"timestamp": t, "type": "damage", "targetID": me}
    melee = [swing(t) for t in range(5_000, 25_000, 2_000)]           # tanking 5-26 s
    sotr = {132403: ("Shield of the Righteous", (53600,))}
    got = am_stats(buffs, [], me, melee, (0, 60_000), sotr)
    assert got["tank_ms"] == 26_000 - 5_000
    assert got["up"][132403] == (10_000 - 5_000) + (26_000 - 20_000)
    # No buff event all fight: up the whole time if they cast it (kept up from before the pull), else never.
    cast = [{"timestamp": 7_000, "type": "cast", "abilityGameID": 53600}]
    assert am_stats([], cast, me, melee, (0, 60_000), sotr)["up"][132403] == 21_000
    assert am_stats([], [], me, melee, (0, 60_000), sotr)["up"][132403] == 0


def test_active_mitigation_comparison_judges_uptime_and_only_shows_tanking_time():
    w = lambda tank, up: {"ms": 100_000, "tank_ms": tank, "up": {132403: up}}
    mine = [w(50_000, 30_000)] * 3 + [w(5_000, 0)]                     # the short-tanking pull isn't judged
    refs = [w(t, int(t * 0.9)) for t in (40_000, 50_000, 60_000, 70_000, 80_000)]
    got = am_compare(mine, refs, {132403: "Shield of the Righteous"})
    rows = {r["kind"]: r for r in got["rows"]}
    assert got["pulls"] == 3 and rows["tanking"]["verdict"] == "info"
    assert rows["am"]["label"] == "Shield of the Righteous up while tanking"
    assert (round(rows["am"]["mine"]), rows["am"]["verdict"]) == (60, "worse")
    assert am_compare(mine[3:] * 4, refs, {}) == {"too_little": 5, "of": 4}     # barely tanked: says so, no rows
    assert am_compare(mine, refs[:3], {}) == {}


def test_a_phase_the_fight_returns_to_counts_its_first_stretch_only():
    assert phase_windows([[1, 0], [2, 100], [1, 125], [2, 225]], 0, 300) == [(1, 0, 100), (2, 100, 125)]


def test_own_death_cut_stops_at_an_unrezzed_death():
    # Died at 50 s, never cast again: the pull stops counting for them there.
    assert own_death_cut([50_000], [10_000, 49_000, 50_500], 120_000) == 50_000
    # Battle-rezzed (cast again at 70 s): the whole pull counts.
    assert own_death_cut([50_000], [10_000, 70_000], 120_000) == 120_000
    # Rezzed, then died again for good: cut at the second death.
    assert own_death_cut([50_000, 90_000], [70_000, 89_000], 120_000) == 90_000
    # A death at or after the pull's end changes nothing.
    assert own_death_cut([130_000], [], 120_000) == 120_000
    assert own_death_cut([], [1], 120_000) == 120_000
