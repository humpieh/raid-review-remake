"""The Coiled Altar's orb wipe trigger: orb_bursts (which Venom Rupture waves lose the pull) and orb_pull_lost (why)."""
from app.mechanics import WIPE_TRIGGERS, orb_bursts, orb_pull_lost

T = WIPE_TRIGGERS["The Coiled Altar"][0]
VR, GREEN, PURPLE, SEVER = 1299838, 1282419, 1310498, 1299684


def wave(t, stack=1, players=20):
    """Every player gets their `stack`-th Venom Rupture stack at t (one ms apart)."""
    return [{"timestamp": t + i, "type": "applydebuff" if stack == 1 else "applydebuffstack", "abilityGameID": VR,
             "targetID": i, "stack": stack} for i in range(players)]


def sever(t):
    return {"timestamp": t, "type": "cast", "abilityGameID": SEVER}


def debuff(t, kind, who, ability):
    return {"timestamp": t, "type": kind, "abilityGameID": ability, "targetID": who}


def test_a_wave_right_after_a_sever_is_the_severs():
    assert orb_bursts(T, wave(23_020), [sever(23_000)], []) == []


def test_a_wave_with_no_sever_loses_the_pull():
    assert orb_bursts(T, wave(87_120), [sever(77_040)], []) == [87_120]


def test_a_few_players_is_not_a_raid_wave():
    assert orb_bursts(T, wave(50_000, players=5), [], []) == []


def test_stage_one_ends_and_its_time_limit_are_nobodys_orb():
    # P2 starting with the wave (the end of Stage One blows up the rest)
    assert orb_bursts(T, wave(137_700), [], [[2, 137_800]]) == []
    # the 172 s time limit: dozens of stacks at once
    assert orb_bursts(T, wave(172_100, stack=80), [], []) == []


def test_missed_sever_blames_the_purple_carrier_the_sever_hit():
    # 11-19 #3: Halvorn's purple ended at the 77 s Sever, the raid blew up 10.06 s later
    events = [debuff(72_100, "applydebuff", 7, PURPLE), debuff(77_070, "removedebuff", 7, PURPLE),
              debuff(70_000, "applydebuff", 8, PURPLE), debuff(75_000, "removedebuff", 8, PURPLE)] + wave(87_120)
    lost = orb_pull_lost(T, 87_120, events, [sever(77_040)])
    assert (lost.lost_at, lost.cause, lost.blamed) == (87_120, "missed-sever", (7,))


def test_missed_sever_without_a_hit_carrier_blames_nobody():
    lost = orb_pull_lost(T, 87_200, wave(87_200), [sever(76_990)])
    assert (lost.cause, lost.blamed) == ("missed-sever", ())


def test_walking_onto_a_purple_with_a_green_blames_that_player():
    # 11-19 #1: Alderan's green ended at 22.09 s, a purple started at 22.10 s, the wave at 22.24 s
    events = [debuff(20_430, "applydebuff", 3, GREEN), debuff(22_090, "removedebuff", 3, GREEN),
              debuff(22_100, "applydebuff", 3, PURPLE), debuff(22_240, "removedebuff", 3, PURPLE)] + wave(22_240)
    lost = orb_pull_lost(T, 22_240, events, [])
    assert (lost.cause, lost.blamed) == ("touch", (3,))


def test_a_green_dropped_then_a_purple_picked_later_is_not_a_touch():
    events = [debuff(20_000, "removedebuff", 3, GREEN), debuff(20_500, "applydebuff", 3, PURPLE)]
    lost = orb_pull_lost(T, 21_000, events, [])
    assert (lost.cause, lost.blamed) == (None, ())


def test_orb_column_counts_the_blamed_players(db):
    """Owner, 2026-12-12: the Mechanics page has an 'Orbs blew up' column = the players blamed for the orb wipe
    (by hand too, any role), like Ula'tek's egg column."""
    from datetime import datetime
    from app.models import Fight, FightPlayer, Raider, Report, Tier, WipeBlame
    from app.routers.mechanics import _mechanic_rows
    tier = Tier(name="Zone", wcl_zone_id=1, is_current=True)
    db.add(tier)
    db.flush()
    rep = Report(wcl_code="C" * 16, tier_id=tier.id, report_date=datetime(2026, 11, 19), ingested_at=datetime.utcnow())
    db.add(rep)
    db.flush()
    lost = Fight(report_id=rep.id, wcl_fight_id=3, boss_name="The Coiled Altar", pull_number=3, start_time_ms=0,
                 lost_at_ms=87_120, lost_to="orb", lost_cause="missed-sever")
    jopzi, tank, other = Raider(name="Halvorn", role="dps"), Raider(name="Tank", role="tank"), Raider(name="Other", role="dps")
    db.add_all([lost, jopzi, tank, other])
    db.flush()
    db.add_all([FightPlayer(fight_id=lost.id, raider_id=r.id, role=r.role) for r in (jopzi, tank, other)]
               + [WipeBlame(fight_id=lost.id, raider_id=jopzi.id),
                  WipeBlame(fight_id=lost.id, raider_id=tank.id, manual=True, note="VOD")])
    db.commit()
    rows = {r["raider"].name: r["counts"].get("orb-wipe", 0) for r in _mechanic_rows(db, tier.id, "The Coiled Altar")}
    assert rows.get("Halvorn") == 1 and rows.get("Tank") == 1 and rows.get("Other", 0) == 0


# --- Toxic Deluge and a purple's blast range (owner, 2026-12-12; wiki + Method) ---
from app.mechanics import blast_yd, orb_ground  # noqa: E402

G_ORB, P_ORB, DELUGE = 1282403, 1309742, 1299960


def orb(t, kind, x, y, inst):
    """An orb landing at (x, y) yd: a cast by the orb NPC, WCL positions in hundredths of a yard."""
    return {"timestamp": t, "type": "cast", "abilityGameID": kind, "sourceID": 50, "sourceInstance": inst,
            "x": x * 100, "y": y * 100}


def test_a_wave_at_toxic_deluge_is_the_purples_left_on_the_ground():
    lost = orb_pull_lost(T, 45_020, wave(45_020), [{"timestamp": 45_000, "type": "cast", "abilityGameID": DELUGE}])
    assert (lost.cause, lost.blamed) == ("deluge", ())


def test_blast_range_is_8_yd_then_6_from_the_hotfix():
    assert blast_yd("2026-10-12") == 8 and blast_yd("2026-10-13") == 6


def test_a_purple_carrier_within_range_of_a_green_is_blamed():
    # 11-19 #2: Bramwyk's purple came within 5.8 yd of a green on the ground as the raid blew up
    casts = [orb(90_000, G_ORB, 10, 0, 1)]
    events = [debuff(95_000, "applydebuff", 4, PURPLE)] + wave(96_600)
    positions = {4: [(95_000, 30, 0), (96_610, 15.8, 0)], 5: [(96_610, 13, 0)]}
    lost = orb_pull_lost(T, 96_600, events, casts, positions, [], blast=6)
    assert (lost.cause, lost.blamed) == ("near", (4,))
    # the same spot outside the range: no cause
    assert orb_pull_lost(T, 96_600, events, casts, positions, [], blast=5).cause is None


def test_a_green_carrier_near_a_green_is_not_a_blast():
    casts = [orb(90_000, G_ORB, 10, 0, 1)]
    events = [debuff(95_000, "applydebuff", 4, GREEN)] + wave(96_600)
    lost = orb_pull_lost(T, 96_600, events, casts, {4: [(96_610, 12, 0)]}, [], blast=8)
    assert lost.cause is None


def test_orbs_on_the_ground_follow_pickups_severs_and_phases():
    casts = [orb(1_000, G_ORB, 0, 10, 1), orb(1_000, P_ORB, 20, 0, 2), orb(1_000, P_ORB, -20, 0, 3)]
    # player 7 picks up the green at 2 s; a Sever at 3 s, its cone toward +x (WCL facing + 180°)
    events = [debuff(2_000, "applydebuff", 7, GREEN)]
    positions = {7: [(2_000, 0.5, 10)]}
    sever_cast = {"timestamp": 3_000, "type": "cast", "abilityGameID": SEVER, "x": 0, "y": 0, "facing": 314}
    left = orb_ground(T, 2_500, events, casts, positions, [])
    assert sorted(o["x"] for o in left) == [-20, 20]
    left = orb_ground(T, 3_500, events, casts + [sever_cast], positions, [])
    assert [o["x"] for o in left] == [-20]         # the Sever's cone (toward +x) took the purple there
    assert orb_ground(T, 3_500, events, casts, positions, [[2, 3_200]]) == []
    # a purple older than a Sever 10.5 s ago is gone (hit, or it would have blown up)
    assert orb_ground(T, 14_000, events, casts + [dict(sever_cast, facing=0)], positions, []) == []


def test_a_purple_carrier_on_the_purple_they_took_is_not_a_blast():
    # just picked up from a pile of purples: one still underfoot isn't a blast (0.8-1.5% false hits, else ~8%)
    casts = [orb(90_000, P_ORB, 10, 0, 1), orb(90_000, P_ORB, 11, 0, 2)]
    events = [debuff(96_000, "applydebuff", 4, PURPLE)] + wave(96_600)
    positions = {4: [(96_000, 10, 0), (96_610, 12, 0)]}
    assert orb_pull_lost(T, 96_600, events, casts, positions, [], blast=8).cause is None


def test_a_carrier_already_in_range_earlier_is_not_the_blast():
    # in range of that green a second before without a blow-up: the orb wasn't really there
    casts = [orb(90_000, G_ORB, 10, 0, 1)]
    events = [debuff(95_000, "applydebuff", 4, PURPLE)] + wave(96_600)
    positions = {4: [(95_600, 14, 0), (96_610, 15, 0)]}
    assert orb_pull_lost(T, 96_600, events, casts, positions, [], blast=6).cause is None


# --- Orbs on the ground from their pulses, the pile at the pickup spot, entering range late (owner, 2026-12-12) ---

def pulses(t0, per, until):
    """The tick_ability's hits from one orb that landed at t0: every `per` ms until `until`."""
    return list(range(t0 + per, until + 1, per))


def test_an_orb_still_pulsing_stays_on_the_ground_when_its_npc_lands_another():
    # WCL reuses orb NPC instances: instance 1 lands a green at (0, 10), then lands another at (30, 0);
    # the first green keeps pulsing, so it is still there (9-20 #2: picked up there 5.5 s later)
    casts = [orb(1_000, G_ORB, 0, 10, 1), orb(5_000, G_ORB, 30, 0, 1)]
    assert [o["x"] for o in orb_ground(T, 8_000, [], casts, {}, [])] == [30]
    ticks = pulses(1_000, 2_000, 8_000) + pulses(5_000, 2_000, 8_000)
    assert sorted(o["x"] for o in orb_ground(T, 8_000, [], casts, {}, [], ticks)) == [0, 30]


def test_an_orb_whose_pulses_stopped_is_not_added():
    casts = [orb(1_000, G_ORB, 0, 10, 1), orb(5_500, G_ORB, 30, 0, 1)]   # off each other's phase
    ticks = pulses(1_000, 2_000, 3_000) + pulses(5_500, 2_000, 20_000)   # the first stopped at 3 s
    assert [o["x"] for o in orb_ground(T, 20_000, [], casts, {}, [], ticks)] == [30]


def test_a_pickup_after_an_orbs_last_pulse_takes_it():
    casts = [orb(1_000, P_ORB, 0, 10, 1), orb(5_000, G_ORB, 30, 0, 1)]
    ticks = pulses(1_000, 1_000, 4_000) + pulses(5_000, 2_000, 8_000)
    events = [debuff(4_200, "applydebuff", 7, PURPLE)]
    left = orb_ground(T, 6_000, events, casts, {7: [(4_200, 0.5, 10)]}, [], ticks)
    assert [o["x"] for o in left] == [30]


def test_a_purple_by_another_purple_away_from_their_pickup_is_a_blast():
    # 9-24 #14: Dellaris picked his purple 13 yd away, then walked within 3.4 yd of another purple
    casts = [orb(90_000, P_ORB, 10, 0, 1), orb(90_000, P_ORB, -10, 0, 2)]
    events = [debuff(96_000, "applydebuff", 4, PURPLE)] + wave(96_600)
    positions = {4: [(96_000, -10, 0), (96_610, 6.6, 0)]}
    assert orb_pull_lost(T, 96_600, events, casts, positions, [], blast=8).blamed == (4,)


def test_a_carrier_coming_into_range_half_a_second_before_is_the_blast():
    # carriers come into range 0.06-0.55 s before the wave
    casts = [orb(90_000, G_ORB, 10, 0, 1)]
    events = [debuff(95_000, "applydebuff", 4, PURPLE)] + wave(96_600)
    positions = {4: [(95_500, 30, 0), (96_100, 15, 0), (96_610, 15, 0)]}
    assert orb_pull_lost(T, 96_600, events, casts, positions, [], blast=6).blamed == (4,)
