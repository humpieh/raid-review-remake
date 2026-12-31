"""Boss mechanics: hit counting, ingestion of mechanic events/participants, the Mechanics page's rows
(GET /api/mechanics) and a raider's own hits (GET /api/raiders/{id})."""
import copy
import json
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from app.mechanics import Mechanic, count_hits
from app.models import Death, Fight, FightPlayer, MechanicEvent, Raider, Report, Tier
from app.routers.mechanics import _mechanic_rows
from app.services.ingestion import run_ingestion

FIXTURES = json.loads((Path(__file__).parent / "fixtures" / "sample_report.json").read_text())
TEST_MECHANICS = {"Gnarlroot": [
    Mechanic("slam", "Slam", "", (("damage", 111),)),
    Mechanic("mark", "Mark", "", (("debuff", 222),)),
    Mechanic("burst-ticks", "Burst ticks", "", (("damage", 333),), ticks_only=True),
]}


def test_carrier_hits_only_while_carrying():
    from app.mechanics import carrier_hits
    EGG, WAVES = 10, 20
    deb = lambda t, target, typ: {"timestamp": t, "targetID": target, "abilityGameID": EGG, "type": typ}
    hit = lambda t, target: {"timestamp": t, "targetID": target, "abilityGameID": WAVES}
    debuffs = [deb(1_000, 1, "applydebuff"), deb(5_000, 1, "removedebuff"),   # player 1 carries 1-5 s
               deb(2_000, 2, "applydebuff")]                                   # player 2 still carrying
    damage = [hit(3_000, 1),      # carrying -> counts
              hit(5_200, 1),      # 0.2 s after the egg ended (the hatching hit logs late) -> counts
              hit(9_000, 1),      # long after -> no
              hit(4_000, 2),      # carrying, never removed -> counts
              hit(4_000, 3)]      # never carried -> no
    assert [(d["targetID"], d["timestamp"]) for d in carrier_hits(damage, debuffs, EGG)] == [(1, 3_000), (1, 5_200), (2, 4_000)]


def test_collisions_need_two_players_at_once():
    from app.mechanics import collisions
    SPLASH = 20
    ev = lambda t, target: {"timestamp": t, "targetID": target, "abilityGameID": SPLASH, "type": "applydebuff"}
    events = [
        ev(5_000, 1), ev(5_100, 2),        # collision: two players within 0.5 s
        ev(30_000, 3),                     # single player: not a provable collision
        ev(60_000, 4), ev(60_000, 5), ev(60_300, 6),   # three-way
        {"timestamp": 70_000, "targetID": 7, "abilityGameID": SPLASH, "type": "removedebuff"},
        {"timestamp": 70_000, "targetID": 8, "abilityGameID": SPLASH, "type": "removedebuff"},
    ]
    assert collisions(events, {SPLASH}) == [(5_000, {1, 2}), (60_000, {4, 5, 6})]


def test_every_hit_counts_and_only_the_same_instant_is_one_hit():
    assert count_hits([]) == 0
    assert count_hits([1000]) == 1
    # A ground effect ticking every 100-300 ms: every tick is a hit, however long they stand in it on purpose
    # (until 2026-12-20, hits under 3 s apart counted once).
    assert count_hits(list(range(0, 10_000, 100))) == 100
    assert count_hits([0, 300, 600, 2_500, 2_700]) == 5
    # The same instant written down twice (a tick's damage and its debuff refresh) is one hit
    assert count_hits([1000, 1000, 1000, 4000]) == 2


@patch("app.mechanics.BOSS_MECHANICS", TEST_MECHANICS)            # used by mechanic_for
@patch("app.services.ingestion.BOSS_MECHANICS", TEST_MECHANICS)
@patch("app.services.ingestion.WCLClient")
def test_ingestion_stores_participants_and_mechanic_events(mock_cls, db):
    report = copy.deepcopy(FIXTURES["report_metadata"])
    for f in report["reportData"]["report"]["fights"]:
        f["friendlyPlayers"] = [1, 2, 3, 4, 5]          # 5 is the NPC boss -> ignored
    wcl = mock_cls.return_value
    wcl.fetch_report.return_value = report
    wcl.fetch_all_deaths.return_value = []
    wcl.fetch_all_casts.return_value = []
    wcl.fetch_damage_taken_by_ability.return_value = [
        {"fight": 1, "targetID": 3, "abilityGameID": 111, "timestamp": 5000, "amount": 900, "type": "damage"},
        # ticks-only mechanic: the impact (no tick flag) is skipped, the tick is kept
        {"fight": 2, "targetID": 2, "abilityGameID": 333, "timestamp": 8000, "amount": 5000, "type": "damage"},
        {"fight": 2, "targetID": 2, "abilityGameID": 333, "timestamp": 9000, "amount": 70, "type": "damage", "tick": True},
        {"fight": 1, "targetID": 5, "abilityGameID": 111, "timestamp": 5000, "amount": 900, "type": "damage"},  # NPC
        {"fight": 2, "targetID": 1, "abilityGameID": 999, "timestamp": 6000, "amount": 1, "type": "damage"},    # untracked
    ]
    wcl.fetch_debuff_applications.return_value = [
        {"fight": 2, "targetID": 4, "abilityGameID": 222, "timestamp": 7000, "type": "applydebuff"},
    ]

    run_ingestion("ABCDEFGH12345678", db)

    assert db.query(FightPlayer).count() == 3 * 4      # 3 pulls x 4 players
    events = {(e.mechanic, db.get(Raider, e.raider_id).name, e.amount) for e in db.query(MechanicEvent)}
    assert events == {("slam", "Dpsmax", 900), ("mark", "Moredps", None), ("burst-ticks", "Healbot", 70)}
    wcl.fetch_damage_taken_by_ability.assert_called_once()
    assert wcl.fetch_damage_taken_by_ability.call_args.args[2] == [111, 333]


def test_page_rows_count_hits_apply_cutoff_and_include_zero_players(db):
    tier = Tier(name="Zone", wcl_zone_id=1, is_current=True)
    db.add(tier)
    db.flush()
    rep = Report(wcl_code="A" * 16, tier_id=tier.id, report_date=datetime(2026, 10, 1), ingested_at=datetime.utcnow())
    db.add(rep)
    db.flush()
    f1 = Fight(report_id=rep.id, wcl_fight_id=1, boss_name="Gnarlroot")
    f2 = Fight(report_id=rep.id, wcl_fight_id=2, boss_name="Gnarlroot")
    alice, bob, carl, hidden = (Raider(name=n) for n in ("Alice", "Bob", "Carl", "Hidden"))
    hidden.is_active = False
    db.add_all([f1, f2, alice, bob, carl, hidden])
    db.flush()
    for f in (f1, f2):
        for r in (alice, bob, carl, hidden):
            db.add(FightPlayer(fight_id=f.id, raider_id=r.id))
    # pull 2: second death at t=10_000 -> later events ignored
    db.add_all([Death(fight_id=f2.id, raider_id=carl.id, report_code=rep.wcl_code, death_order=o, time_ms=t)
                for o, t in ((1, 9_000), (2, 10_000))])
    ev = lambda f, r, m, t: MechanicEvent(fight_id=f.id, raider_id=r.id, mechanic=m, ability_id=1, time_ms=t)
    db.add_all([
        ev(f1, alice, "slam", 1000), ev(f1, alice, "slam", 1500),   # two ticks 500 ms apart: two hits
        ev(f1, alice, "slam", 9000),                                # separate hit
        ev(f2, alice, "slam", 9500),                                # pull 2, before cutoff
        ev(f2, alice, "slam", 20_000),                              # after 2nd death -> ignored
        ev(f1, bob, "mark", 2000),
        ev(f1, hidden, "mark", 2000),
    ])
    db.commit()

    with patch("app.routers.mechanics.BOSS_MECHANICS", TEST_MECHANICS):
        rows = _mechanic_rows(db, tier.id, "Gnarlroot")

    table = {r["raider"].name: (r["pulls"], r["counts"], r["total"]) for r in rows}
    assert table == {
        "Alice": (2, {"slam": 4, "mark": 0, "burst-ticks": 0}, 4),
        "Bob": (2, {"slam": 0, "mark": 1, "burst-ticks": 0}, 1),
        "Carl": (2, {"slam": 0, "mark": 0, "burst-ticks": 0}, 0),      # zero hits still listed
    }                                                                  # hidden raider excluded
    assert [r["raider"].name for r in rows] == ["Alice", "Bob", "Carl"]


def test_raider_mechanics_tab_lists_hits(db):
    """The raider page's Mechanics tab (GET /api/raiders/{id}, mechanic_groups): one row per mechanic with
    every hit's time into the pull and its damage, and none for a role the mechanic leaves out."""
    from fastapi.testclient import TestClient
    from app.database import get_db
    from app.main import app

    tier = Tier(name="Zone", wcl_zone_id=1, is_current=True)
    db.add(tier)
    db.flush()
    rep = Report(wcl_code="A" * 16, tier_id=tier.id, report_date=datetime(2026, 10, 1), ingested_at=datetime.utcnow())
    db.add(rep)
    db.flush()
    fight = Fight(report_id=rep.id, wcl_fight_id=7, boss_name="Gnarlroot", pull_number=3, start_time_ms=100_000)
    dps, tank = Raider(name="Dps", role="dps"), Raider(name="Tanky", role="tank")
    db.add_all([fight, dps, tank])
    db.flush()
    ev = lambda r, m, t, amt: MechanicEvent(fight_id=fight.id, raider_id=r.id, mechanic=m, ability_id=111, time_ms=t, amount=amt)
    db.add_all([
        ev(dps, "slam", 165_000, 1000), ev(dps, "slam", 170_000, 500),   # a hit at 1:05, one at 1:10
        ev(dps, "slam", 200_000, 700),                                   # third hit at 1:40
        ev(tank, "slam", 165_000, 1000),                                 # tank: excluded role
    ])
    db.commit()
    mechanics = {"Gnarlroot": [Mechanic("slam", "Slam", "", (("damage", 111),), exclude_roles=("tank",))]}

    app.dependency_overrides[get_db] = lambda: db
    try:
        with patch("app.mechanics.BOSS_MECHANICS", mechanics):
            dps_groups = TestClient(app).get(f"/api/raiders/{dps.id}").json()["mechanic_groups"]
            tank_groups = TestClient(app).get(f"/api/raiders/{tank.id}").json()["mechanic_groups"]
    finally:
        app.dependency_overrides.clear()

    assert [(g["boss"], g["mechanic"]) for g in dps_groups] == [("Gnarlroot", "Slam")]   # one summary row: "Slam"
    (slam,) = dps_groups
    assert [h["at"] for h in slam["hits"]] == ["1:05", "1:10", "1:40"]                  # every hit, oldest first
    assert [h["damage"] for h in slam["hits"]] == [1000, 500, 700]                      # the damage per hit
    assert [h["link"] for h in slam["hits"]] == [f"https://www.warcraftlogs.com/reports/{rep.wcl_code}"
                                                 f"#fight=7&start={t - 5_000}&end={t + 5_000}"
                                                 for t in (165_000, 170_000, 200_000)]
    assert tank_groups == []   # Slam doesn't count for tanks: nothing to list for Tanky


def test_rows_include_per_pull_rate_and_avoidable_damage(db):
    tier = Tier(name="Zone", wcl_zone_id=1, is_current=True)
    db.add(tier)
    db.flush()
    rep = Report(wcl_code="A" * 16, tier_id=tier.id, report_date=datetime(2026, 10, 1), ingested_at=datetime.utcnow())
    db.add(rep)
    db.flush()
    f1, f2 = Fight(report_id=rep.id, wcl_fight_id=1, boss_name="Gnarlroot"), Fight(report_id=rep.id, wcl_fight_id=2, boss_name="Gnarlroot")
    p = Raider(name="P", role="dps")
    db.add_all([f1, f2, p])
    db.flush()
    db.add_all([FightPlayer(fight_id=f.id, raider_id=p.id, role="dps") for f in (f1, f2)])
    db.add_all([Death(fight_id=f1.id, raider_id=p.id, report_code=rep.wcl_code, death_order=o, time_ms=t)
                for o, t in ((1, 50_000), (2, 60_000))])
    ev = lambda f, t, amt: MechanicEvent(fight_id=f.id, raider_id=p.id, mechanic="slam", ability_id=111, time_ms=t, amount=amt)
    db.add_all([ev(f1, 1_000, 300), ev(f1, 1_500, 200),   # two hits 500 ms apart, 500 damage together
                ev(f1, 70_000, 9_999),                    # after the 2nd death: ignored
                ev(f2, 5_000, 1_000)])                    # third hit
    db.commit()
    with patch("app.routers.mechanics.BOSS_MECHANICS", {"Gnarlroot": [Mechanic("slam", "Slam", "", (("damage", 111),))]}):
        (row,) = _mechanic_rows(db, tier.id, "Gnarlroot")
    assert (row["total"], row["per_pull"], row["damage"], row["damage_per_pull"]) == (3, 1.5, 1_500, 750.0)


def test_role_is_judged_per_pull(db):
    """A DPS who tanked one night (Emberly, Guardian on 2026-10-04): Sever while tanking
    doesn't count; Sever on their DPS nights does."""
    tier = Tier(name="Zone", wcl_zone_id=1, is_current=True)
    db.add(tier)
    db.flush()
    rep = Report(wcl_code="A" * 16, tier_id=tier.id, report_date=datetime(2026, 10, 1), ingested_at=datetime.utcnow())
    db.add(rep)
    db.flush()
    tank_pull = Fight(report_id=rep.id, wcl_fight_id=1, boss_name="Gnarlroot")
    dps_pull = Fight(report_id=rep.id, wcl_fight_id=2, boss_name="Gnarlroot")
    druid = Raider(name="Druid", role="dps")
    db.add_all([tank_pull, dps_pull, druid])
    db.flush()
    db.add_all([FightPlayer(fight_id=tank_pull.id, raider_id=druid.id, role="tank", spec="Guardian"),
                FightPlayer(fight_id=dps_pull.id, raider_id=druid.id, role="dps", spec="Balance")])
    ev = lambda f, t: MechanicEvent(fight_id=f.id, raider_id=druid.id, mechanic="sever", ability_id=1, time_ms=t)
    db.add_all([ev(tank_pull, 10_000), ev(tank_pull, 50_000), ev(tank_pull, 90_000), ev(dps_pull, 10_000)])
    db.commit()

    mechanics = {"Gnarlroot": [Mechanic("sever", "Sever", "", (("damage", 1),), exclude_roles=("tank",))]}
    with patch("app.routers.mechanics.BOSS_MECHANICS", mechanics):
        (row,) = _mechanic_rows(db, tier.id, "Gnarlroot")
    assert row["counts"]["sever"] == 1 and row["pulls"] == 2


def test_death_mechanic_counts_only_deaths_by_that_ability(db):
    tier = Tier(name="Zone", wcl_zone_id=1, is_current=True)
    db.add(tier)
    db.flush()
    rep = Report(wcl_code="A" * 16, tier_id=tier.id, report_date=datetime(2026, 10, 1), ingested_at=datetime.utcnow())
    db.add(rep)
    db.flush()
    fight = Fight(report_id=rep.id, wcl_fight_id=1, boss_name="Gnarlroot")
    a, b, c = Raider(name="A", role="dps"), Raider(name="B", role="dps"), Raider(name="C", role="dps")
    db.add_all([fight, a, b, c])
    db.flush()
    db.add_all([FightPlayer(fight_id=fight.id, raider_id=r.id, role="dps") for r in (a, b, c)])
    death = lambda r, o, aid, ww=False: Death(fight_id=fight.id, raider_id=r.id, report_code=rep.wcl_code,
                                             death_order=o, time_ms=1000 * o, ability_id=aid, is_wipe_wipe=ww)
    db.add_all([death(a, 1, 500), death(b, 2, 999), death(c, 3, 500, ww=True)])   # B: other ability; C: wipe-wipe
    # Damage events from the same ability are ignored for a death mechanic.
    db.add(MechanicEvent(fight_id=fight.id, raider_id=b.id, mechanic="grave", ability_id=500, time_ms=100))
    db.commit()

    mechanics = {"Gnarlroot": [Mechanic("grave", "Grave (deaths)", "", (("death", 500),))]}
    with patch("app.routers.mechanics.BOSS_MECHANICS", mechanics):
        rows = {r["raider"].name: r["counts"]["grave"] for r in _mechanic_rows(db, tier.id, "Gnarlroot")}
    assert rows == {"A": 1, "B": 0, "C": 0}


def test_excluded_role_is_not_counted(db):
    tier = Tier(name="Zone", wcl_zone_id=1, is_current=True)
    db.add(tier)
    db.flush()
    rep = Report(wcl_code="A" * 16, tier_id=tier.id, report_date=datetime(2026, 10, 1), ingested_at=datetime.utcnow())
    db.add(rep)
    db.flush()
    fight = Fight(report_id=rep.id, wcl_fight_id=1, boss_name="Gnarlroot")
    tank, dps = Raider(name="Tanky", role="tank"), Raider(name="Dps", role="dps")
    db.add_all([fight, tank, dps])
    db.flush()
    db.add_all([FightPlayer(fight_id=fight.id, raider_id=r.id) for r in (tank, dps)])
    db.add_all([MechanicEvent(fight_id=fight.id, raider_id=r.id, mechanic="slam", ability_id=1, time_ms=1000)
                for r in (tank, dps)])
    db.commit()

    mechanics = {"Gnarlroot": [Mechanic("slam", "Slam", "", (("damage", 111),), exclude_roles=("tank",))]}
    with patch("app.routers.mechanics.BOSS_MECHANICS", mechanics):
        rows = {r["raider"].name: (r["counts"]["slam"], r["total"]) for r in _mechanic_rows(db, tier.id, "Gnarlroot")}
    assert rows == {"Tanky": (None, 0), "Dps": (1, 1)}


def test_first_players_counts_only_the_first_n_players_per_pull(db):
    """Ula'tek eggs: first 2 players hit by Noxious Splash, first player hatched by Caustic Waves."""
    mechs = {"Gnarlroot": [Mechanic("egg", "Egg", "", (("debuff", 3), ("carrier-hit", 4)),
                                    first_players=((3, 2), (4, 1))),
                           Mechanic("slam", "Slam", "", (("damage", 1),))]}
    tier = Tier(name="Zone", wcl_zone_id=1, is_current=True)
    db.add(tier)
    db.flush()
    rep = Report(wcl_code="B" * 16, tier_id=tier.id, report_date=datetime(2026, 10, 1), ingested_at=datetime.utcnow())
    db.add(rep)
    db.flush()
    f1 = Fight(report_id=rep.id, wcl_fight_id=1, boss_name="Gnarlroot")
    f2 = Fight(report_id=rep.id, wcl_fight_id=2, boss_name="Gnarlroot")
    alice, bob, carl, dave = (Raider(name=n) for n in ("Alice", "Bob", "Carl", "Dave"))
    db.add_all([f1, f2, alice, bob, carl, dave])
    db.flush()
    for f in (f1, f2):
        for r in (alice, bob, carl, dave):
            db.add(FightPlayer(fight_id=f.id, raider_id=r.id))
    ev = lambda f, r, a, t: MechanicEvent(fight_id=f.id, raider_id=r.id, mechanic="slam" if a == 1 else "egg",
                                          ability_id=a, time_ms=t)
    db.add_all([
        ev(f1, alice, 3, 5_000), ev(f1, bob, 3, 5_000), ev(f1, alice, 3, 5_200),  # splash: Alice + Bob collide
        ev(f1, carl, 3, 5_000),                     # same ms, 3rd in event order -> not counted
        ev(f1, alice, 3, 30_000),                   # Alice's later splash -> ignored
        ev(f1, dave, 4, 60_000), ev(f1, carl, 4, 70_000),   # waves: only Dave (first) counts
        ev(f1, carl, 1, 50_000),                    # other mechanics unaffected
        ev(f2, carl, 3, 1_000),                     # pull 2 has its own firsts
    ])
    db.commit()

    with patch("app.routers.mechanics.BOSS_MECHANICS", mechs), patch("app.mechanics.BOSS_MECHANICS", mechs):
        rows = {r["raider"].name: r["counts"] for r in _mechanic_rows(db, tier.id, "Gnarlroot")}
    assert rows == {"Alice": {"egg": 1, "slam": 0}, "Bob": {"egg": 1, "slam": 0},
                    "Carl": {"egg": 1, "slam": 1}, "Dave": {"egg": 1, "slam": 0}}


def test_splashes_at_the_soak_cast_dont_count_or_take_a_first_place(db):
    """Ula'tek: eggs broken by the slam (2.5 s before it to 0.5 s after) are the planned soak."""
    mechs = {"Gnarlroot": [Mechanic("egg", "Egg", "", (("debuff", 3),), first_players=((3, 2),), soak=(99, (3,)))]}
    tier = Tier(name="Zone", wcl_zone_id=1, is_current=True)
    db.add(tier)
    db.flush()
    rep = Report(wcl_code="C" * 16, tier_id=tier.id, report_date=datetime(2026, 10, 1), ingested_at=datetime.utcnow())
    db.add(rep)
    db.flush()
    f = Fight(report_id=rep.id, wcl_fight_id=1, boss_name="Gnarlroot", soak_times=json.dumps([40_000, 43_600]))
    alice, bob, carl, dave = (Raider(name=n) for n in ("Alice", "Bob", "Carl", "Dave"))
    db.add_all([f, alice, bob, carl, dave])
    db.flush()
    for r in (alice, bob, carl, dave):
        db.add(FightPlayer(fight_id=f.id, raider_id=r.id))
    ev = lambda r, t, detail=None: MechanicEvent(fight_id=f.id, raider_id=r.id, mechanic="egg", ability_id=3,
                                                 time_ms=t, detail=detail)
    db.add_all([
        ev(alice, 37_600),   # 2.4 s before the slam -> soak
        ev(bob, 40_400),     # 0.4 s after -> soak
        ev(carl, 37_000),    # 3 s before -> a real crack, counts
        ev(dave, 50_000),    # later crack: 2nd real one (the soaks didn't take the places)
    ])
    db.commit()

    with patch("app.routers.mechanics.BOSS_MECHANICS", mechs), patch("app.mechanics.BOSS_MECHANICS", mechs):
        rows = {r["raider"].name: r["counts"]["egg"] for r in _mechanic_rows(db, tier.id, "Gnarlroot")}
    assert rows == {"Alice": 0, "Bob": 0, "Carl": 1, "Dave": 1}

    # Owner (2026-10-26): a collision at the slam isn't the soak — both count (pull 2, its own firsts).
    f2 = Fight(report_id=rep.id, wcl_fight_id=2, boss_name="Gnarlroot", soak_times=json.dumps([40_000]))
    db.add(f2)
    db.flush()
    db.add_all([FightPlayer(fight_id=f2.id, raider_id=r.id) for r in (alice, bob, carl, dave)])
    ev2 = lambda r, t, detail=None: MechanicEvent(fight_id=f2.id, raider_id=r.id, mechanic="egg", ability_id=3,
                                                  time_ms=t, detail=detail)
    db.add_all([
        ev2(carl, 38_900),                                    # solo splash at the slam -> soak
        ev2(alice, 38_900), ev2(bob, 38_900, "collided with Alice"), ev2(alice, 38_900, "collided with Bob"),
        ev2(bob, 38_950),
    ])
    db.commit()
    with patch("app.routers.mechanics.BOSS_MECHANICS", mechs), patch("app.mechanics.BOSS_MECHANICS", mechs):
        rows = {r["raider"].name: r["counts"]["egg"] for r in _mechanic_rows(db, tier.id, "Gnarlroot")}
    assert rows == {"Alice": 1, "Bob": 1, "Carl": 1, "Dave": 1}


def test_a_hit_in_two_columns_counts_once_in_the_total(db):
    """Ula'tek: Caustic Waves hatching your egg shows under both columns, but the total counts it once."""
    mechs = {"Gnarlroot": [Mechanic("waves", "Waves", "", (("damage", 4),), same_as=("egg", 4)),
                           Mechanic("egg", "Egg", "", (("carrier-hit", 4),), first_players=((4, 1),))]}
    tier = Tier(name="Zone", wcl_zone_id=1, is_current=True)
    db.add(tier)
    db.flush()
    rep = Report(wcl_code="D" * 16, tier_id=tier.id, report_date=datetime(2026, 10, 1), ingested_at=datetime.utcnow())
    db.add(rep)
    db.flush()
    f = Fight(report_id=rep.id, wcl_fight_id=1, boss_name="Gnarlroot")
    alice, bob = Raider(name="Alice"), Raider(name="Bob")
    db.add_all([f, alice, bob])
    db.flush()
    db.add_all([FightPlayer(fight_id=f.id, raider_id=r.id) for r in (alice, bob)])
    ev = lambda r, key, t: MechanicEvent(fight_id=f.id, raider_id=r.id, mechanic=key, ability_id=4, time_ms=t, amount=100)
    db.add_all([
        ev(alice, "waves", 10_000), ev(alice, "waves", 11_000), ev(alice, "egg", 10_000),  # carrying: both columns
        ev(alice, "waves", 40_000),                                                       # no egg: a wave hit
        ev(bob, "waves", 20_000), ev(bob, "egg", 20_000),   # 2nd carrier hit: egg not counted (pull lost), wave is
    ])
    db.commit()

    with patch("app.routers.mechanics.BOSS_MECHANICS", mechs), patch("app.mechanics.BOSS_MECHANICS", mechs):
        rows = {r["raider"].name: r for r in _mechanic_rows(db, tier.id, "Gnarlroot")}
    # Two wave hits a second apart are two hits since 2026-12-20 (they merged into one before); each is the
    # same mistake as the egg hit, so the total and the damage still count that mistake once.
    assert {n: r["counts"] for n, r in rows.items()} == {"Alice": {"waves": 3, "egg": 1}, "Bob": {"waves": 1, "egg": 0}}
    assert {n: r["total"] for n, r in rows.items()} == {"Alice": 2, "Bob": 1}
    assert {n: r["damage"] for n, r in rows.items()} == {"Alice": 300, "Bob": 100}   # the egg's 100 not twice


def test_egg_column_on_a_viper_pull_is_the_wipe_blames(db):
    """Owner, 2026-10-27: on a pull lost to the viper, egg hatched = exactly the blamed players (by hand
    too, tanks included); a neighbour's splash doesn't count there. Other pulls keep the event rules."""
    from app.models import WipeBlame
    tier = Tier(name="Zone", wcl_zone_id=1, is_current=True)
    db.add(tier)
    db.flush()
    rep = Report(wcl_code="B" * 16, tier_id=tier.id, report_date=datetime(2026, 10, 1), ingested_at=datetime.utcnow())
    db.add(rep)
    db.flush()
    lost = Fight(report_id=rep.id, wcl_fight_id=1, boss_name="Ula'tek", pull_number=1, start_time_ms=0,
                 lost_at_ms=60_000, lost_to="viper", lost_cause="caustic")
    other = Fight(report_id=rep.id, wcl_fight_id=2, boss_name="Ula'tek", pull_number=2, start_time_ms=100_000)
    carrier, tank, bystander, manual = (Raider(name="Carrier", role="dps"), Raider(name="Tank", role="tank"),
                                        Raider(name="Bystander", role="dps"), Raider(name="Manual", role="dps"))
    db.add_all([lost, other, carrier, tank, bystander, manual])
    db.flush()
    db.add_all([FightPlayer(fight_id=f.id, raider_id=r.id, role=r.role)
                for f in (lost, other) for r in (carrier, tank, bystander, manual)])
    ev = lambda f, r, aid, t, detail=None: MechanicEvent(fight_id=f.id, raider_id=r.id, mechanic="egg-hatched",
                                                         ability_id=aid, time_ms=t, amount=100, detail=detail)
    db.add_all([
        ev(lost, carrier, 1292403, 60_050, "hit by Caustic Waves"),   # their egg: the blamed hit
        ev(lost, bystander, 1307635, 60_060),                          # splashed next to it: not on them
        ev(other, bystander, 1307635, 150_000),                        # no viper here: event rules
        WipeBlame(fight_id=lost.id, raider_id=carrier.id), WipeBlame(fight_id=lost.id, raider_id=tank.id),
        WipeBlame(fight_id=lost.id, raider_id=manual.id, manual=True, note="VOD"),   # no event of their own
    ])
    db.commit()

    rows = {r["raider"].name: r["counts"]["egg-hatched"] for r in _mechanic_rows(db, tier.id, "Ula'tek")}
    assert rows == {"Carrier": 1, "Tank": 1, "Bystander": 1, "Manual": 1}
