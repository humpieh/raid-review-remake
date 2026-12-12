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
