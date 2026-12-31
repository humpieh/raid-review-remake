"""JSON for the Angular app (web/): GET /api/raiders/{id} (the raider page), GET /api/tools (the Defensives
page) and GET /api/raiders/{id}/improve/result (an Improve analysis) return what those pages are built
from, as plain data, from the page's own session (the visitor's guild and difficulty)."""
import json
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient

from app import difficulty
from app.database import get_db
from app.main import app
from app.models import (CastEvent, Death, Fight, FightPlayer, ImproveAnalysis, KillParse, MechanicEvent, Raider,
                        Report, Tier, UtilityEvent, WipeBlame)
from app.routers.raiders import raider_context
from app.routers.tools import tools_context

MYTHIC, HEROIC = 5, 4          # Warcraft Logs' ids; said "Mythic" and "Heroic" to people
CODE = {"n1": "A" * 16, "n2": "B" * 16, "n3": "C" * 16, "old": "D" * 16}
WCL = "https://www.warcraftlogs.com/reports/"

# An analysis as run_analysis stores it (app/services/improve.py): a JSON document the tab renders.
RESULT = {"boss": "Ula'tek", "class": "Rogue", "spec": "Assassination", "metric": "dps", "tank": False,
          "item_level": 333, "bracket": [332, 334], "ref_days": 14, "from_pull": {"night": "2026-10-01", "pull": 2},
          "references": [{"name": "Top", "server": "S", "region": "EU", "amount": 5e5, "item_level": 333,
                          "report": "R" * 16, "fight": 1, "start_time": 0, "flags": []}],
          "build": {"n_refs": 1, "hero": {"mine": None, "counts": []}, "effects": [], "stats": []},
          "rotation": {"phases": [], "cooldowns": [], "pulls": 3, "horizon_s": 100}}


@pytest.fixture
def client(db):
    """The app on the test database. Its page session is told the difficulty the visitor looks at, as
    get_db does in the app, so these routes see one difficulty exactly as the pages do."""
    def page_session():
        db.info["difficulty_view"] = difficulty.current_id()
        yield db
    app.dependency_overrides[get_db] = page_session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def data(db):
    """Two tiers. In the current one: Fenwick (dps) with Tanky and Other on three Mythic nights — Ula'tek
    lost to a viper Fenwick hatched, Ula'tek again, a Coiled Altar kill, Sszorak twice, one more Ula'tek
    pull later — and two Heroic Ula'tek pulls. Bench only has a pull in the old tier; Hidden is inactive."""
    tier = Tier(name="Liberation of Undermine", wcl_zone_id=244, is_current=True)
    old = Tier(name="Nerub-ar Palace", wcl_zone_id=19, is_current=False)
    db.add_all([tier, old])
    db.flush()
    now = datetime.utcnow
    n1 = Report(wcl_code=CODE["n1"], tier_id=tier.id, report_date=datetime(2026, 10, 1), ingested_at=now())
    n2 = Report(wcl_code=CODE["n2"], tier_id=tier.id, report_date=datetime(2026, 10, 8), ingested_at=now())
    n3 = Report(wcl_code=CODE["n3"], tier_id=tier.id, report_date=datetime(2026, 12, 23), ingested_at=now())
    then = Report(wcl_code=CODE["old"], tier_id=old.id, report_date=datetime(2025, 1, 1), ingested_at=now())
    me = Raider(name="Fenwick", role="dps", class_name="Rogue", spec_name="Assassination")
    tank = Raider(name="Tanky", role="tank", class_name="Warrior", spec_name="Protection")
    other = Raider(name="Other", role="dps", class_name="Mage", spec_name="Fire")
    bench, hidden = Raider(name="Bench"), Raider(name="Hidden", role="dps", is_active=False)
    db.add_all([n1, n2, n3, then, me, tank, other, bench, hidden])
    db.flush()

    fight = lambda rep, fid, boss, pull, start, difficulty=MYTHIC, **k: Fight(
        report_id=rep.id, wcl_fight_id=fid, boss_name=boss, pull_number=pull, start_time_ms=start, difficulty=difficulty, **k)
    ulatek1 = fight(n1, 1, "Ula'tek", 1, 0, is_kill=False, lost_to="viper", lost_at_ms=119_000, lost_cause="caustic", lost_from_deaths=1)
    ulatek2 = fight(n1, 2, "Ula'tek", 2, 200_000, is_kill=False)
    altar1 = fight(n1, 3, "The Coiled Altar", 1, 300_000, is_kill=True, encounter_id=3492)
    sszorak1 = fight(n2, 1, "Sszorak", 1, 0, is_kill=False)
    sszorak2 = fight(n2, 2, "Sszorak", 2, 100_000, is_kill=True)
    ulatek3 = fight(n3, 1, "Ula'tek", 1, 0, is_kill=False)
    heroic1 = fight(n2, 9, "Ula'tek", 1, 0, HEROIC, is_kill=False)
    heroic2 = fight(n2, 10, "Ula'tek", 2, 50_000, HEROIC, is_kill=False)
    old1 = fight(then, 1, "Ula'tek", 1, 0, is_kill=False)
    db.add_all([ulatek1, ulatek2, altar1, sszorak1, sszorak2, ulatek3, heroic1, heroic2, old1])
    db.flush()
    db.add_all([FightPlayer(fight_id=f.id, raider_id=r.id, role=r.role)
                for f, rs in ((ulatek1, (me, tank, other)), (ulatek2, (me, tank, other)), (altar1, (me, tank)),
                              (sszorak1, (me, other)), (sszorak2, (me, other)), (ulatek3, (me, tank)),
                              (heroic1, (me,)), (heroic2, (me,)), (old1, (bench,)))
                for r in rs])

    death = lambda rep, f, r, order, t, name, aid, hits=None: Death(
        fight_id=f.id, raider_id=r.id, report_code=rep.wcl_code, death_order=order, time_ms=t, ability_name=name,
        ability_id=aid, last_hits=json.dumps(hits) if hits else None)
    db.add_all([
        death(n1, ulatek1, me, 1, 100_000, "Caustic Waves", 1292403,
              [{"name": "Noxious Splash", "id": 1307635}, {"name": "Caustic Waves", "id": 1292403}]),
        death(n1, ulatek2, other, 1, 250_000, "Noxious Splash", 1307635),
        death(n1, ulatek2, me, 2, 260_000, "Noxious Splash", 1307635),
        death(n1, altar1, me, 1, 350_000, "Gravebound", 1297906),           # on a kill: listed, not counted
        death(n2, sszorak1, me, 1, 40_000, "Tempest", 1287083, [{"name": "Ravage", "id": 1277101}]),
        death(n2, heroic1, me, 1, 10_000, "Caustic Waves", 1292403),        # Heroic
        death(then, old1, bench, 1, 1_000, "Something", 1),
    ])

    cast = lambda rep, f, r, kind, name, aid, t, heal=None: CastEvent(
        fight_id=f.id, raider_id=r.id, report_code=rep.wcl_code, event_type=kind, ability_name=name, ability_id=aid,
        time_ms=t, heal_amount=heal)
    db.add_all([
        cast(n1, ulatek1, me, "defensive_cd", "Feint", 1966, 95_000),
        cast(n1, ulatek1, me, "hp_pot", "Healthstone", 6262, 80_000, 150_000),
        cast(n1, ulatek1, tank, "defensive_cd", "Shield Wall", 871, 30_000),
        cast(n1, ulatek2, other, "defensive_cd", "Ice Block", 45438, 30_000),
        cast(n2, sszorak1, me, "defensive_cd", "Evasion", 5277, 20_000),
        cast(n2, sszorak1, me, "defensive_cd", "Evasion", 5277, 35_000),
        cast(n2, sszorak1, other, "defensive_cd", "Ice Block", 45438, 30_000),
        cast(n2, sszorak1, other, "defensive_cd", "Ice Block", 45438, 31_000),
        cast(n2, sszorak1, other, "defensive_cd", "Ice Block", 45438, 32_000),
        cast(n2, sszorak2, me, "defensive_cd", "Feint", 1966, 170_000),
        cast(n2, sszorak2, me, "defensive_cd", "Feint", 1966, 175_000),
        cast(n2, sszorak2, me, "hp_pot", "Healthstone", 6262, 150_000, 0),        # two pots: one a drill-down
        cast(n2, sszorak2, me, "hp_pot", "Healthstone", 6262, 160_000, 50_000),
        cast(n2, sszorak2, other, "hp_pot", "Healthstone", 6262, 180_000, 2_500_000),
    ])

    hit = lambda f, r, key, aid, t, amount=None, detail=None: MechanicEvent(
        fight_id=f.id, raider_id=r.id, mechanic=key, ability_id=aid, time_ms=t, amount=amount, detail=detail)
    db.add_all([
        hit(ulatek1, me, "caustic-waves", 1292403, 100_500, 540_000),
        hit(ulatek2, me, "egg-hatched", 1307635, 259_000, 306_000, "collided with Other"),
        hit(ulatek2, me, "egg-hatched", 1307635, 265_000, 999_999),             # after the 2nd death: not counted
        hit(sszorak1, me, "tempest", 1287083, 30_000, 100),
        hit(sszorak1, me, "tempest", 1287083, 31_000, 200),                     # every hit counts
        hit(heroic1, me, "caustic-waves", 1292403, 10_500, 99_000),             # Heroic
        WipeBlame(fight_id=ulatek1.id, raider_id=me.id),
        KillParse(fight_id=altar1.id, raider_id=me.id, metric="dps", parse_pct=96.4, ilvl_parse_pct=88.5,
                  amount=1_234_567, spec="Assassination"),
        KillParse(fight_id=sszorak2.id, raider_id=me.id, metric="dps", parse_pct=42.0, amount=900.0, spec="Assassination"),
        KillParse(fight_id=sszorak2.id, raider_id=other.id, metric="hps", parse_pct=80.0, amount=1_500_000.0, spec="Fire"),
    ])

    kick = lambda f, r, kind, target: UtilityEvent(fight_id=f.id, raider_id=r.id, kind=kind, target_name=target, time_ms=1)
    db.add_all([kick(sszorak1, me, "interrupt", "Vilebolt") for _ in range(2)] + [
        kick(sszorak1, me, "interrupt", "Rot Spray"), kick(sszorak1, me, "dispel", "Venom"),
        kick(sszorak1, other, "dispel", "Venom"), kick(sszorak1, other, "dispel", "Venom"),
        kick(sszorak1, hidden, "interrupt", "Nowhere"),                          # hidden from the dashboard
        kick(heroic1, me, "interrupt", "Heroic only"),
    ])

    at = datetime(2026, 12, 23, 18, 0, 0)
    db.add_all([
        ImproveAnalysis(raider_id=me.id, boss_name="Ula'tek", status="done", updated_at=datetime(2026, 12, 22, 19, 5, 9),
                        last_fight_id=ulatek2.id, result=json.dumps(RESULT)),
        ImproveAnalysis(raider_id=me.id, boss_name="Sszorak", status="queued", message="Waiting to start", updated_at=at),
        ImproveAnalysis(raider_id=me.id, boss_name="The Coiled Altar", status="running", message="Reading their build", updated_at=at),
        ImproveAnalysis(raider_id=me.id, boss_name="Nek'zali the Soulcoiler", status="failed",
                        message="Not enough Warcraft Logs points: 300 of 3600 left this hour", updated_at=at),
        ImproveAnalysis(raider_id=me.id, boss_name="Entombed Sentinels", status="done", updated_at=at, result="not json"),
        # An Update that failed keeps the previous result: new pulls are still counted, the result isn't sent.
        ImproveAnalysis(raider_id=me.id, boss_name="Vashnik the Malignant", status="failed", message="Only 3 top parses",
                        updated_at=at, last_fight_id=ulatek1.id, result=json.dumps(RESULT)),
    ])
    db.commit()
    return SimpleNamespace(db=db, tier=tier, old=old, me=me, tank=tank, other=other, bench=bench, ulatek2=ulatek2)


def _assert_plain(value, path="context"):
    """Nothing lazy, nothing of the server: JSON's own types, and dates (FastAPI writes them as YYYY-MM-DD).
    Tuples are lists to JSON. Anything else here would be an ORM object or worse."""
    if isinstance(value, dict):
        for key, item in value.items():
            assert not key.startswith("_"), f"{path}.{key} is private"
            _assert_plain(item, f"{path}.{key}")
    elif isinstance(value, (list, tuple)):
        for i, item in enumerate(value):
            _assert_plain(item, f"{path}[{i}]")
    else:
        assert value is None or isinstance(value, (str, int, float, bool, date, datetime)), f"{path} is {type(value).__name__}"


def _without_sort_key(rows):
    return [{k: v for k, v in r.items() if k != "_sort"} for r in rows]


# --- The raider page -----------------------------------------------------------------------------------------

def test_raider_json_is_what_the_page_is_built_from(client, data):
    got = client.get(f"/api/raiders/{data.me.id}")
    assert got.status_code == 200
    built = raider_context(data.db, data.me.id)
    _assert_plain(built)
    assert got.json() == jsonable_encoder(built)
    assert not {"request", "flash_messages", "html"} & set(got.json())      # the page's, not the data's
    assert set(got.json()) == {"raider", "tier", "boss_summary", "parse_rows", "death_timeline", "mechanic_groups",
                               "night_trend", "header", "cast_timeline", "chart_labels", "chart_data", "raid_nights",
                               "boss_names", "boss_nights", "all_tiers", "selected_tier_id"}


def test_raider_json_header_and_filters(client, data):
    got = client.get(f"/api/raiders/{data.me.id}").json()
    assert got["raider"] == {"id": data.me.id, "name": "Fenwick", "role": "dps", "class_name": "Rogue",
                             "spec_name": "Assassination", "is_active": True}
    assert got["tier"] == {"id": data.tier.id, "name": "Liberation of Undermine", "is_current": True}
    assert got["selected_tier_id"] == data.tier.id
    assert got["all_tiers"] == [{"id": data.tier.id, "name": "Liberation of Undermine", "is_current": True},
                                {"id": data.old.id, "name": "Nerub-ar Palace", "is_current": False}]
    # Mythic until the visitor picks: six pulls, three deaths on four wipes against the raid's 4 on 10.
    assert got["header"] == {"pulls": 6, "death_rate": 0.75, "raid_rate": 0.4, "tone": "bad",
                             "hits_per_pull": 1.0, "defs_per_pull": 5 / 6}
    assert got["raid_nights"] == ["2026-12-23", "2026-10-08", "2026-10-01"]
    assert got["boss_names"] == ["Sszorak", "The Coiled Altar", "Ula'tek"]        # raid order (app/mechanics.py)
    assert got["boss_nights"] == {"Sszorak": ["2026-10-08"], "The Coiled Altar": ["2026-10-01"],
                                  "Ula'tek": ["2026-12-23", "2026-10-01"]}


def test_raider_json_overview_tab(client, data):
    got = client.get(f"/api/raiders/{data.me.id}").json()
    assert got["boss_summary"] == [
        {"boss_name": "Sszorak", "pulls": 2, "night_pulls": {"2026-10-08": 2}, "wipes": 1, "night_wipes": {"2026-10-08": 1},
         "raid_rate": 0.5, "deaths": 1, "night_deaths": {"2026-10-08": 1}, "caused": 0, "night_caused": {}, "nights": ["2026-10-08"]},
        {"boss_name": "The Coiled Altar", "pulls": 1, "night_pulls": {"2026-10-01": 1}, "wipes": 0, "night_wipes": {"2026-10-01": 0},
         "raid_rate": 0, "deaths": 0, "night_deaths": {}, "caused": 0, "night_caused": {}, "nights": ["2026-10-01"]},
        {"boss_name": "Ula'tek", "pulls": 3, "night_pulls": {"2026-10-01": 2, "2026-12-23": 1}, "wipes": 3,
         "night_wipes": {"2026-10-01": 2, "2026-12-23": 1}, "raid_rate": 0.375, "deaths": 2, "night_deaths": {"2026-10-01": 2},
         "caused": 1, "night_caused": {"2026-10-01": 1}, "nights": ["2026-12-23", "2026-10-01"]},
    ]
    assert got["night_trend"] == [
        {"night": "2026-10-01", "pulls": 3, "wipes": 2, "deaths": 2, "hits": 4, "damage": 846_000,
         "death_rate": 1.0, "hit_rate": 4 / 3, "damage_rate": 282_000, "bar": 1.0},
        {"night": "2026-10-08", "pulls": 2, "wipes": 1, "deaths": 1, "hits": 2, "damage": 300,
         "death_rate": 1.0, "hit_rate": 1.0, "damage_rate": 150.0, "bar": 1.0},
        {"night": "2026-12-23", "pulls": 1, "wipes": 1, "deaths": 0, "hits": 0, "damage": 0,
         "death_rate": 0.0, "hit_rate": 0.0, "damage_rate": 0.0, "bar": 0.0},
    ]
    week = lambda d: datetime(2026, 10, d).strftime("%Y-W%V")
    assert (got["chart_labels"], got["chart_data"]) == ([week(1), week(8)], [3, 1])   # deaths per week


def test_raider_json_parses_and_deaths_tabs(client, data):
    got = client.get(f"/api/raiders/{data.me.id}").json()
    assert got["parse_rows"] == [
        {"boss_name": "Sszorak", "nights": ["2026-10-08"], "kills": [
            {"parse": 42.0, "ilvl_parse": None, "amount": 900.0, "metric": "dps", "spec": "Assassination", "night": "2026-10-08",
             "link": f"{WCL}{CODE['n2']}#fight=2&type=damage-done"}]},
        {"boss_name": "The Coiled Altar", "nights": ["2026-10-01"], "kills": [
            {"parse": 96.4, "ilvl_parse": 88.5, "amount": 1_234_567.0, "metric": "dps", "spec": "Assassination", "night": "2026-10-01",
             "link": f"{WCL}{CODE['n1']}#fight=3&type=damage-done"}]},
        {"boss_name": "Ula'tek", "nights": ["2026-12-23", "2026-10-01"], "kills": []},        # pulled, no kill
    ]
    assert got["death_timeline"] == [
        {"date": "2026-10-01", "boss": "Ula'tek", "pull": 1, "is_kill": False, "ability": "Caustic Waves", "ability_id": 1292403,
         "last_hits": [{"name": "Noxious Splash", "id": 1307635}, {"name": "Caustic Waves", "id": 1292403}],
         "link": f"{WCL}{CODE['n1']}#fight=1&start=95000&end=105000", "survival_abilities": [["Feint", -5.0]]},
        {"date": "2026-10-01", "boss": "Ula'tek", "pull": 2, "is_kill": False, "ability": "Noxious Splash", "ability_id": 1307635,
         "last_hits": None, "link": f"{WCL}{CODE['n1']}#fight=2&start=255000&end=265000", "survival_abilities": []},
        {"date": "2026-10-01", "boss": "The Coiled Altar", "pull": 1, "is_kill": True, "ability": "Gravebound", "ability_id": 1297906,
         "last_hits": None, "link": f"{WCL}{CODE['n1']}#fight=3&start=345000&end=355000", "survival_abilities": []},
        {"date": "2026-10-08", "boss": "Sszorak", "pull": 1, "is_kill": False, "ability": "Tempest", "ability_id": 1287083,
         "last_hits": [{"name": "Ravage", "id": 1277101}],
         "link": f"{WCL}{CODE['n2']}#fight=1&start=35000&end=45000", "survival_abilities": [["Evasion", -5.0], ["Evasion", -20.0]]},
    ]


def test_raider_json_mechanics_and_tools_tabs(client, data):
    got = client.get(f"/api/raiders/{data.me.id}").json()
    groups = got["mechanic_groups"]
    assert [(g["boss"], g["key"], len(g["hits"]), g["damage"]) for g in groups] == [
        ("Sszorak", "tempest", 2, 300), ("The Coiled Altar", "gravebound-deaths", 1, 0),
        ("Ula'tek", "caustic-waves", 1, 540_000), ("Ula'tek", "egg-hatched", 2, 306_000)]
    assert groups[0]["hits"][0] == {"date": "2026-10-08", "boss": "Sszorak", "pull": 1, "key": "tempest", "mechanic": "Tempest",
                                    "note": "Hit by Tempest (one per hit — the damage-over-time ticks don't add up)",
                                    "ability_id": 1287083, "at": "0:30", "damage": 100, "detail": None,
                                    "link": f"{WCL}{CODE['n2']}#fight=1&start=25000&end=35000", "twice": False, "copy_damage": 0}
    assert [(h["at"], h["damage"], h["detail"]) for h in groups[1]["hits"]] == [("0:50", None, None)]     # died to it
    assert [(h["at"], h["damage"], h["detail"]) for h in groups[2]["hits"] + groups[3]["hits"]] == [
        ("1:40", 540_000, None),
        ("1:59", None, "Caustic Waves hatched their egg"),      # blamed for the viper on the pull before
        ("0:59", 306_000, "collided with Other")]
    assert all("_sort" not in h for g in groups for h in g["hits"])

    casts = got["cast_timeline"]
    assert [(c["date"], c["boss"], c["pull"], c["ability"], c["type"], c["count"], c["heal_amount"], c["is_overheal"], len(c["instances"]))
            for c in casts] == [
        ("2026-10-01", "Ula'tek", 1, "Feint", "defensive_cd", 1, None, False, 0),
        ("2026-10-01", "Ula'tek", 1, "Healthstone", "hp_pot", 1, "150K", False, 0),
        ("2026-10-08", "Sszorak", 1, "Evasion", "defensive_cd", 2, None, False, 0),
        ("2026-10-08", "Sszorak", 2, "Feint", "defensive_cd", 2, None, False, 0),
        ("2026-10-08", "Sszorak", 2, "Healthstone", "hp_pot", 2, "50K", False, 2)]
    assert casts[4]["instances"] == [
        {"heal_amount": None, "is_overheal": True, "link": f"{WCL}{CODE['n2']}#fight=2&start=145000&end=155000"},
        {"heal_amount": "50K", "is_overheal": False, "link": f"{WCL}{CODE['n2']}#fight=2&start=155000&end=165000"}]
    assert casts[0]["link"] == f"{WCL}{CODE['n1']}#fight=1&start=90000&end=100000"


def test_the_raider_page_still_renders_from_the_same_data(client, data):
    """The page reads the same context; only the request and the flash messages are added for it."""
    page = client.get(f"/raiders/{data.me.id}")
    assert page.status_code == 200 and 'data-boss="Ula&#39;tek" data-nights="2026-12-23,2026-10-01"' in page.text
    assert 'data-total-pulls="3"' in page.text and 'id="improveBoss"' in page.text
    unknown = client.get("/raiders/999999", follow_redirects=False)
    assert unknown.status_code == 302 and unknown.headers["location"] == "/dashboard"


def test_an_unknown_raider_is_404(client, data):
    answer = client.get("/api/raiders/999999")
    assert answer.status_code == 404 and answer.json() == {"detail": "Raider not found."}


def test_raider_json_follows_the_tier_parameter(client, data):
    got = client.get(f"/api/raiders/{data.bench.id}", params={"tier_id": data.old.id}).json()
    assert got["tier"] == {"id": data.old.id, "name": "Nerub-ar Palace", "is_current": False}
    assert got["selected_tier_id"] == data.old.id and got["raid_nights"] == ["2025-01-01"]
    assert [(b["boss_name"], b["pulls"], b["deaths"]) for b in got["boss_summary"]] == [("Ula'tek", 1, 1)]
    assert [d["date"] for d in got["death_timeline"]] == ["2025-01-01"]
    # The same raider in the current tier (the default): nothing there.
    now = client.get(f"/api/raiders/{data.bench.id}").json()
    assert now["selected_tier_id"] == data.tier.id and now["boss_summary"] == [] and now["death_timeline"] == []
    assert now["header"] == {"pulls": 0, "death_rate": None, "raid_rate": 0.4, "tone": "", "hits_per_pull": None, "defs_per_pull": None}


def test_a_visitor_looking_at_heroic_sees_heroic_pulls_only(client, data):
    """The session get_db hands out sees one difficulty (app/difficulty.py): Mythic until the visitor picks,
    Heroic after they do — for the JSON exactly as for the page."""
    mythic = client.get(f"/api/raiders/{data.me.id}").json()
    assert mythic["header"]["pulls"] == 6 and len(mythic["death_timeline"]) == 4
    assert client.post("/view/difficulty", json={"difficulty": HEROIC}).json()["name"] == "Heroic"

    heroic = client.get(f"/api/raiders/{data.me.id}").json()
    assert heroic["header"] == {"pulls": 2, "death_rate": 0.5, "raid_rate": 0.5, "tone": "good",
                                "hits_per_pull": 0.5, "defs_per_pull": 0.0}
    assert [(b["boss_name"], b["pulls"], b["deaths"], b["night_pulls"]) for b in heroic["boss_summary"]] == [
        ("Ula'tek", 2, 1, {"2026-10-08": 2})]
    assert [(d["date"], d["pull"], d["ability"]) for d in heroic["death_timeline"]] == [("2026-10-08", 1, "Caustic Waves")]
    assert [(g["boss"], g["key"], g["damage"]) for g in heroic["mechanic_groups"]] == [("Ula'tek", "caustic-waves", 99_000)]
    assert heroic["cast_timeline"] == [] and heroic["parse_rows"] == []
    assert heroic["raid_nights"] == mythic["raid_nights"]           # the nights of the tier, every difficulty


# --- The Defensives page -------------------------------------------------------------------------------------

def test_tools_json_is_what_the_page_is_built_from(client, data):
    got = client.get("/api/tools")
    assert got.status_code == 200
    built = tools_context(data.db, "defensives")
    _assert_plain(built)
    assert got.json() == jsonable_encoder(built)
    assert not {"request", "flash_messages"} & set(got.json())
    assert set(got.json()) == {"tier", "all_tiers", "selected_tier_id", "filter", "rows", "boss_names", "raid_nights",
                               "selected_night", "selected_boss"}


def test_tools_json_defensives_and_hp_pots(client, data):
    got = client.get("/api/tools").json()
    assert (got["filter"], got["selected_night"], got["selected_boss"], got["selected_tier_id"]) == ("defensives", "", "", data.tier.id)
    assert got["boss_names"] == ["Sszorak", "The Coiled Altar", "Ula'tek"] and got["raid_nights"] == ["2026-12-23", "2026-10-08", "2026-10-01"]
    assert got["rows"] == [
        {"raider_id": data.me.id, "raider": "Fenwick", "class_name": "Rogue", "role": "dps", "total": 5,
         "top_abilities": ["Feint ×3", "Evasion ×2"], "per_fight": "0.8", "total_heal": None, "avg_heal": None},
        {"raider_id": data.other.id, "raider": "Other", "class_name": "Mage", "role": "dps", "total": 4,
         "top_abilities": ["Ice Block ×4"], "per_fight": "1.0", "total_heal": None, "avg_heal": None},
        {"raider_id": data.tank.id, "raider": "Tanky", "class_name": "Warrior", "role": "tank", "total": 1,
         "top_abilities": ["Shield Wall ×1"], "per_fight": "0.2", "total_heal": None, "avg_heal": None},
    ]
    pots = client.get("/api/tools", params={"filter": "hp_pots"}).json()
    assert pots["filter"] == "hp_pots"
    assert [(r["raider"], r["total"], r["per_fight"], r["total_heal"], r["avg_heal"], r["top_abilities"]) for r in pots["rows"]] == [
        ("Fenwick", 3, "0.5", "200K", "67K", ["Healthstone ×3"]), ("Other", 1, "0.2", "2.5M", "2.5M", ["Healthstone ×1"])]
    assert client.get("/api/tools", params={"filter": "nowhere"}).json()["rows"] == []


def test_tools_json_utility(client, data):
    got = client.get("/api/tools", params={"filter": "utility"}).json()
    assert got["rows"] == [
        {"raider": {"id": data.me.id, "name": "Fenwick", "class_name": "Rogue", "role": "dps"}, "pulls": 6,
         "interrupts": 3, "dispels": 1, "interrupts_pp": 0.5, "dispels_pp": 0.167,   # three decimals at most
         "top_interrupts": ["Vilebolt ×2", "Rot Spray ×1"], "top_dispels": ["Venom ×1"]},
        {"raider": {"id": data.other.id, "name": "Other", "class_name": "Mage", "role": "dps"}, "pulls": 4,
         "interrupts": 0, "dispels": 2, "interrupts_pp": 0.0, "dispels_pp": 0.5,
         "top_interrupts": [], "top_dispels": ["Venom ×2"]},
    ]                                                               # Hidden is hidden from the dashboard
    page = client.get("/tools", params={"filter": "utility"})
    assert page.status_code == 200 and "Fenwick" in page.text and "Hidden" not in page.text


def test_tools_json_follows_the_filters(client, data):
    night = client.get("/api/tools", params={"night": "2026-10-08"}).json()
    assert (night["selected_night"], night["boss_names"]) == ("2026-10-08", ["Sszorak"])
    assert [(r["raider"], r["total"], r["per_fight"]) for r in night["rows"]] == [("Fenwick", 4, "2.0"), ("Other", 3, "1.5")]
    boss = client.get("/api/tools", params={"boss": "Ula'tek", "filter": "hp_pots"}).json()
    assert (boss["selected_boss"], [(r["raider"], r["total"]) for r in boss["rows"]]) == ("Ula'tek", [("Fenwick", 1)])
    both = client.get("/api/tools", params={"filter": "utility", "boss": "Sszorak", "night": "2026-10-08"}).json()
    assert [(r["raider"]["name"], r["pulls"], r["interrupts"], r["dispels"]) for r in both["rows"]] == [
        ("Fenwick", 2, 3, 1), ("Other", 2, 0, 2)]
    old = client.get("/api/tools", params={"tier_id": data.old.id}).json()
    assert (old["selected_tier_id"], old["rows"], old["boss_names"], old["raid_nights"]) == (data.old.id, [], ["Ula'tek"], ["2025-01-01"])


def test_tools_json_shows_the_visitors_difficulty(client, data):
    assert [r["raider"] for r in client.get("/api/tools").json()["rows"]] == ["Fenwick", "Other", "Tanky"]
    assert client.post("/view/difficulty", json={"difficulty": HEROIC}).status_code == 200
    heroic = client.get("/api/tools").json()
    assert heroic["boss_names"] == ["Ula'tek"] and heroic["rows"] == []          # no defensive cast on Heroic here
    utility = client.get("/api/tools", params={"filter": "utility"}).json()
    assert [(r["raider"]["name"], r["pulls"], r["interrupts"], r["dispels"]) for r in utility["rows"]] == [("Fenwick", 2, 1, 0)]


def test_json_without_a_tier(client, db):
    loner = Raider(name="Loner", role="healer")
    db.add(loner)
    db.commit()
    got = client.get(f"/api/raiders/{loner.id}").json()
    assert got["tier"] is None and got["selected_tier_id"] is None and got["all_tiers"] == []
    assert (got["header"], got["boss_summary"], got["death_timeline"], got["cast_timeline"], got["raid_nights"]) == (None, [], [], [], [])
    tools = client.get("/api/tools").json()
    assert tools["tier"] is None and tools["rows"] == [] and tools["selected_tier_id"] is None and tools["filter"] == "defensives"


# --- An Improve analysis's result ----------------------------------------------------------------------------

def test_improve_result_answers_each_state(client, data):
    url = f"/api/raiders/{data.me.id}/improve/result"
    assert client.get(url, params={"boss": "The Twin Fangs"}).json() == {"status": "none"}       # never asked
    assert client.get(f"/api/raiders/999999/improve/result", params={"boss": "Ula'tek"}).json() == {"status": "none"}
    assert client.get(url).status_code == 422                                                 # boss is required
    at = "2026-12-23T18:00:00+00:00"
    assert client.get(url, params={"boss": "Sszorak"}).json() == {
        "status": "queued", "message": "Waiting to start", "updated_at": at, "new_pulls": None}
    assert client.get(url, params={"boss": "The Coiled Altar"}).json() == {
        "status": "running", "message": "Reading their build", "updated_at": at, "new_pulls": None}
    assert client.get(url, params={"boss": "Nek'zali the Soulcoiler"}).json() == {
        "status": "failed", "message": "Not enough Warcraft Logs points: 300 of 3600 left this hour", "updated_at": at, "new_pulls": None}
    # An Update that failed keeps the old result: its new pulls count, but the result isn't sent.
    assert client.get(url, params={"boss": "Vashnik the Malignant"}).json() == {
        "status": "failed", "message": "Only 3 top parses", "updated_at": at, "new_pulls": 0}


def test_improve_result_is_the_stored_analysis(client, data):
    got = client.get(f"/api/raiders/{data.me.id}/improve/result", params={"boss": "Ula'tek"}).json()
    assert got == {"status": "done", "message": None, "updated_at": "2026-12-22T19:05:09+00:00", "new_pulls": 1, "result": RESULT}
    json.dumps(got)                                                      # the whole answer is JSON already
    # The page's own state route says the same and adds the rendered HTML; it's as it was.
    state = client.get(f"/raiders/{data.me.id}/improve", params={"boss": "Ula'tek"}).json()
    assert (state["status"], state["new_pulls"], state["updated_at"]) == ("done", 1, "2026-12-22T19:05")
    assert 'data-ui="improve-scope"' in state["html"] and "html" not in got
    # The one pull since the analysis is a Mythic one: looking at Heroic, the count is Heroic pulls.
    client.post("/view/difficulty", json={"difficulty": HEROIC})
    heroic = client.get(f"/api/raiders/{data.me.id}/improve/result", params={"boss": "Ula'tek"}).json()
    assert heroic["new_pulls"] == 2 and heroic["result"] == RESULT


def test_improve_result_that_isnt_json_is_null(client, data):
    got = client.get(f"/api/raiders/{data.me.id}/improve/result", params={"boss": "Entombed Sentinels"}).json()
    assert got["status"] == "done" and got["result"] is None and got["new_pulls"] == 0


def test_improve_result_starts_nothing(client, data, monkeypatch):
    queue = MagicMock()
    monkeypatch.setattr("app.routers.improve.improve_queue", queue)
    for boss in ("Sszorak", "The Coiled Altar", "Ula'tek"):
        assert client.get(f"/api/raiders/{data.me.id}/improve/result", params={"boss": boss}).status_code == 200
    queue.enqueue.assert_not_called()
    queue.run_if_free.assert_not_called()
    queue.run_one.assert_not_called()
    queue.fail_cut_off.assert_not_called()                              # not hosted: nothing to cut off


def test_an_analysis_cut_off_hosted_is_failed_in_the_result_too(client, data, monkeypatch):
    """Hosted, an analysis silent on its progress for longer than its lease was cut off with its request:
    the state route marks it failed before reading it, and so does this one."""
    from app.routers import improve as improve_router
    from app.services.improve import LEASE_S
    monkeypatch.setattr(improve_router, "store", SimpleNamespace(hosted=lambda: True))   # this router alone believes it
    row = data.db.query(ImproveAnalysis).filter_by(boss_name="The Coiled Altar").one()
    row.updated_at = datetime.utcnow() - timedelta(seconds=LEASE_S + 1)
    data.db.commit()
    got = client.get(f"/api/raiders/{data.me.id}/improve/result", params={"boss": "The Coiled Altar"}).json()
    assert got["status"] == "failed" and "Try again" in got["message"] and "result" not in got
    assert data.db.query(ImproveAnalysis).filter_by(boss_name="The Coiled Altar").one().status == "failed"
