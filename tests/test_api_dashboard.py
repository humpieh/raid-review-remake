"""JSON for the Angular app (docs/api/): GET /api/context, what every page's sidebar and filter bar are built
from, and GET /api/dashboard, the dashboard page's own data. Both come from the visitor's session (get_db), so
they show the guild and the difficulty the visitor looks at."""
import json
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import difficulty, guilds
from app.database import get_db
from app.death_limit import DEFAULT_DEATH_LIMIT
from app.main import app
from app.models import CastEvent, Death, Fight, FightPlayer, MechanicEvent, Raider, Report, Tier, WipeBlame
from app.routers.dashboard import MIN_PULLS_FOR_RANKING, dashboard_context
from app.routers.guilds import context_data, guild_nav

NEK, ALTAR, ULATEK = "Nek'zali the Soulcoiler", "The Coiled Altar", "Ula'tek"   # raid order: first, sixth, last
NIGHT_1, NIGHT_2 = "2026-12-03", "2026-12-06"
# What GET /api/dashboard answers with (docs/api/dashboard.md): the Dashboard page's filter bar, roster and stats.
PAGE_KEYS = {"tier", "all_tiers", "selected_tier_id", "raiders", "hidden_raiders", "s", "min_pulls", "raid_nights",
             "selected_night", "boss_names", "selected_boss"}
STATS_KEYS = {"deaths", "defs", "pots", "pulls", "wipe_pulls", "death_rate", "def_rate", "pot_rate", "avoidable",
              "avoidable_rate", "wipes_caused", "death_colors", "summary"}


@pytest.fixture()
def client(db):
    """The app on the test's database. The override stands in for get_db and does what it does for a page's session
    (app/database.py): it tells the session the difficulty the visitor looks at."""
    def page_session():
        db.info["difficulty_view"] = difficulty.current_id()
        yield db

    app.dependency_overrides[get_db] = page_session
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
        db.info["difficulty_view"] = None


@pytest.fixture()
def raid(db):
    """Two tiers. In the current one: three logs over two nights, five Mythic pulls and two Heroic pulls, deaths on
    every wipe, a defensive and a pot, a mechanic hit, and a pull lost to a viper with someone blamed for it."""
    last = Tier(name="Last Raid", wcl_zone_id=52, is_current=False,
                start_date=datetime(2026, 4, 1), end_date=datetime(2026, 8, 31))
    current = Tier(name="This Raid", wcl_zone_id=53, is_current=True)
    roster = [Raider(name=n, role=role, class_name=cls, spec_name=spec) for n, role, cls, spec in (
        ("Anna", "tank", "Warrior", "Protection"), ("Bjorn", "tank", "Paladin", "Protection"),
        ("Ciri", "healer", "Druid", "Restoration"), ("Dario", "healer", "Shaman", "Restoration"),
        ("Edda", "healer", "Priest", "Discipline"), ("Finn", "dps", "Mage", "Fire"),
        ("Greta", "dps", "Mage", "Arcane"), ("Hugo", "dps", "Rogue", "Assassination"),
        ("Iris", "dps", "Hunter", "Marksmanship"), ("Jens", "dps", "Warlock", "Destruction"),
        ("Kira", "dps", "Death Knight", "Unholy"), ("Lars", "dps", "Evoker", "Devastation"))]
    gone = Raider(name="Quitter", role="dps", class_name="Mage", spec_name="Fire", is_active=False)
    db.add_all([last, current, *roster, gone])
    db.flush()
    everyone = [r.name for r in roster]
    ten = everyone[:10]                                     # the smaller group of the Heroic pulls

    def report(code, tier, when):
        rep = Report(wcl_code=code * 16, tier_id=tier.id, report_date=when)
        db.add(rep)
        db.flush()
        return rep

    def pull(rep, n, boss, difficulty_id, kill, who, dead=(), lost=None):
        fight = Fight(report_id=rep.id, wcl_fight_id=n, boss_name=boss, difficulty=difficulty_id, is_kill=kill,
                      pull_number=n)
        if lost:
            fight.lost_at_ms, fight.lost_to, fight.lost_cause, fight.lost_from_deaths = lost
        db.add(fight)
        db.flush()
        for name in who:
            db.add(FightPlayer(fight_id=fight.id, raider_id=by_name[name].id, role=by_name[name].role))
        for order, name in enumerate(dead, 1):
            db.add(Death(fight_id=fight.id, raider_id=by_name[name].id, report_code=rep.wcl_code, death_order=order,
                         time_ms=40_000 * order, ability_name="Axe Grinder", ability_id=1285017))
        return fight

    by_name = {r.name: r for r in roster}
    pull(report("0", last, datetime(2026, 7, 2, 20, 0)), 1, NEK, difficulty.MYTHIC, True, ten)
    first = report("1", current, datetime(2026, 12, 3, 20, 0))
    nek_wipe = pull(first, 1, NEK, difficulty.MYTHIC, False, everyone, dead=("Anna", "Bjorn"))
    pull(first, 2, NEK, difficulty.MYTHIC, True, everyone)
    altar = pull(first, 3, ALTAR, difficulty.MYTHIC, False, everyone, dead=("Ciri", "Dario"))
    second = report("2", current, datetime(2026, 12, 6, 20, 0))
    pull(second, 1, NEK, difficulty.MYTHIC, True, everyone)
    viper = pull(second, 2, ULATEK, difficulty.MYTHIC, False, everyone, dead=("Finn", "Greta"),
                 lost=(120_000, "viper", "collision", 3))   # the trigger loses the pull from the 3rd death on
    pull(second, 3, ULATEK, difficulty.HEROIC, False, ten, dead=("Hugo",))
    third = report("3", current, datetime(2026, 12, 6, 21, 30))    # a second log of the same night
    pull(third, 1, ULATEK, difficulty.HEROIC, False, ten, dead=("Hugo", "Iris"))
    db.add_all([
        CastEvent(fight_id=nek_wipe.id, raider_id=by_name["Anna"].id, report_code=first.wcl_code,
                  event_type="defensive_cd", ability_name="Shield Wall", ability_id=871, time_ms=10_000, deaths_before=0),
        CastEvent(fight_id=nek_wipe.id, raider_id=by_name["Anna"].id, report_code=first.wcl_code,
                  event_type="hp_pot", ability_name="Healthstone", ability_id=6262, time_ms=20_000, deaths_before=0),
        CastEvent(fight_id=altar.id, raider_id=by_name["Edda"].id, report_code=first.wcl_code, event_type="defensive_cd",
                  ability_name="Power Word: Barrier", ability_id=62618, time_ms=95_000, deaths_before=2),  # too late
        MechanicEvent(fight_id=altar.id, raider_id=by_name["Finn"].id, mechanic="axe-grinder", ability_id=1285017,
                      time_ms=10_000, amount=300_000),
        WipeBlame(fight_id=viper.id, raider_id=by_name["Kira"].id),
    ])
    db.commit()
    return SimpleNamespace(last=last, current=current, gone=gone, everyone=everyone, ten=ten,
                           six=("Anna", "Bjorn", "Ciri", "Dario", "Finn", "Greta"),   # who died on a Mythic wipe
                           ids={r.name: r.id for r in [*roster, gone]})


def _assert_plain(value, path="answer"):
    """JSON's own types only, under text keys: no row, nothing lazy, nothing a serialiser has to guess at."""
    if isinstance(value, dict):
        assert all(isinstance(key, str) for key in value), path
        for key, item in value.items():
            _assert_plain(item, f"{path}.{key}")
    elif isinstance(value, list):
        for i, item in enumerate(value):
            _assert_plain(item, f"{path}[{i}]")
    else:
        assert value is None or isinstance(value, (str, int, float, bool)), (path, type(value))


# --- GET /api/context --------------------------------------------------------------------------------------------

def test_context_is_what_the_sidebar_and_filter_bar_are_built_from(client, raid):
    rival = guilds.add("Rival", server="Kazzak", server_slug="kazzak", region="eu", wcl_id=42)
    guilds.update(rival.id, label="Scout", auto_import=True)

    resp = client.get("/api/context")

    assert resp.status_code == 200 and resp.headers["content-type"].startswith("application/json")
    context = resp.json()
    assert set(context) == {"guild", "guilds", "difficulty", "tiers", "officer"}
    assert context["officer"] is None                        # the desktop app has no sign-in
    assert context_data(None, {"username": "bob", "is_admin": False})["officer"] == {
        "username": "bob", "is_admin": False}
    assert context["guild"] == {"id": "main", "label": "Testguild"}
    assert context["guilds"] == guild_nav()["guilds"] == [
        {"id": "main", "label": "Testguild", "server": "", "region": "", "wcl_id": None, "live": False, "auto": False},
        {"id": "rival", "label": "Scout", "server": "Kazzak", "region": "EU", "wcl_id": 42, "live": False, "auto": True}]
    # The switch: Mythic until the visitor picks. Each difficulty's pulls in the current tier, counted with the
    # route's own session (a session of its own would find no tables here, and count nothing); the last tier's
    # pull isn't in it.
    assert context["difficulty"] == {"current": difficulty.MYTHIC, "name": "Mythic", "options": [
        {"id": difficulty.HEROIC, "name": "Heroic", "pulls": 2}, {"id": difficulty.MYTHIC, "name": "Mythic", "pulls": 5}]}
    # The filter bar's Tier dropdown, as every page lists it: every tier by id, the current one marked
    assert context["tiers"] == [{"id": raid.last.id, "name": "Last Raid", "wcl_zone_id": 52, "is_current": False},
                                {"id": raid.current.id, "name": "This Raid", "wcl_zone_id": 53, "is_current": True}]


def test_the_visitor_looking_at_heroic_sees_heroic_pulls(client, raid):
    ids = {name: str(rid) for name, rid in raid.ids.items()}
    assert client.post("/view/difficulty", json={"difficulty": difficulty.HEROIC}).json()["name"] == "Heroic"

    switch = client.get("/api/context").json()["difficulty"]
    assert (switch["current"], switch["name"]) == (difficulty.HEROIC, "Heroic")
    assert [option["pulls"] for option in switch["options"]] == [2, 5]      # both are still counted

    data = client.get("/api/dashboard").json()
    assert data["s"]["summary"] == {"nights": 1, "pulls": 2, "killed": "0/1", "raid_death_rate": "0.15"}
    assert data["s"]["pulls"] == {ids[n]: 2 for n in raid.ten}              # the two Heroic groups, nobody else
    assert data["s"]["deaths"] == {ids["Hugo"]: 2, ids["Iris"]: 1}
    assert data["s"]["avoidable"] == {} and data["s"]["defs"] == {}         # those were on Mythic pulls
    assert data["boss_names"] == [ULATEK]                                   # the Heroic pulls' boss alone
    assert data["raid_nights"] == [NIGHT_2, NIGHT_1]                        # nights come from the tier's logs, all of them

    assert TestClient(app).get("/api/context").json()["difficulty"]["name"] == "Mythic"   # another visitor: Mythic


def test_context_without_a_guild_shown(registry):
    """No guild tracked: no guild to show, nothing to count or list. (Through the app the request doesn't reach the
    route today: with no guild tracked, needs_a_guild in app/main.py answers 409 on every path outside
    _NO_GUILD_OK, /api/context among them.)"""
    registry.unlink()
    assert guilds.all_guilds() == []
    assert context_data(None) == {
        "guild": None, "guilds": [],
        "difficulty": {"current": difficulty.MYTHIC, "name": "Mythic", "options": [
            {"id": difficulty.HEROIC, "name": "Heroic", "pulls": 0}, {"id": difficulty.MYTHIC, "name": "Mythic", "pulls": 0}]},
        "tiers": [], "officer": None}


# --- GET /api/dashboard -------------------------------------------------------------------------------------------

def test_dashboard_json_is_what_the_page_is_built_from(client, raid):
    ids = {name: str(rid) for name, rid in raid.ids.items()}

    resp = client.get("/api/dashboard")

    assert resp.status_code == 200 and resp.headers["content-type"].startswith("application/json")
    data = resp.json()
    assert set(data) == PAGE_KEYS            # the Dashboard page's data, whole

    # The filter bar
    assert data["tier"] == {"id": raid.current.id, "name": "This Raid", "wcl_zone_id": 53, "is_current": True,
                            "start_date": None, "end_date": None}
    assert data["all_tiers"] == [
        {"id": raid.last.id, "name": "Last Raid", "wcl_zone_id": 52, "is_current": False,
         "start_date": "2026-04-01T00:00:00", "end_date": "2026-08-31T00:00:00"}, data["tier"]]
    assert data["selected_tier_id"] == raid.current.id
    assert data["raid_nights"] == [NIGHT_2, NIGHT_1]                 # most recent first
    assert data["selected_night"] == "" and data["selected_boss"] == ""
    assert data["boss_names"] == [NEK, ALTAR, ULATEK]                # raid order (BOSS_ORDER)
    assert data["min_pulls"] == MIN_PULLS_FOR_RANKING == 10

    # The roster: the active raiders by role then name, each with what the page's table shows
    assert [(r["name"], r["role"]) for r in data["raiders"]] == [
        ("Anna", "tank"), ("Bjorn", "tank"), ("Ciri", "healer"), ("Dario", "healer"), ("Edda", "healer"),
        ("Finn", "dps"), ("Greta", "dps"), ("Hugo", "dps"), ("Iris", "dps"), ("Jens", "dps"), ("Kira", "dps"),
        ("Lars", "dps")]
    assert data["raiders"][0] == {"id": raid.ids["Anna"], "name": "Anna", "role": "tank", "class_name": "Warrior",
                                  "spec_name": "Protection", "is_active": True}
    assert data["hidden_raiders"] == [{"id": raid.ids["Quitter"], "name": "Quitter", "role": "dps",
                                       "class_name": "Mage", "spec_name": "Fire", "is_active": False}]

    # The stats: per raider, keyed by raider id as a string, as JSON carries them
    s = data["s"]
    assert set(s) == STATS_KEYS
    assert s["summary"] == {"nights": 2, "pulls": 5, "killed": "1/3", "raid_death_rate": "0.17"}
    assert s["pulls"] == {ids[n]: 5 for n in raid.everyone}
    assert s["wipe_pulls"] == {ids[n]: 3 for n in raid.everyone}
    assert s["deaths"] == {ids[n]: 1 for n in raid.six}              # wipes only: a death on a kill costs nothing
    assert s["death_rate"] == {ids[n]: (1 / 3 if n in raid.six else 0.0) for n in raid.everyone}
    assert s["defs"] == {ids["Anna"]: 1}                             # Edda's came after her pull's 2nd death
    assert s["def_rate"] == {ids[n]: (0.2 if n == "Anna" else 0.0) for n in raid.everyone}
    assert s["pots"] == {ids["Anna"]: 1}
    assert s["pot_rate"] == {ids[n]: (0.2 if n == "Anna" else 0.0) for n in raid.everyone}
    assert s["avoidable"] == {ids["Finn"]: 300_000}
    assert s["avoidable_rate"] == {ids[n]: (60_000.0 if n == "Finn" else 0.0) for n in raid.everyone}
    assert s["wipes_caused"] == {}                                   # at 2 deaths the viper came too late to lose it
    assert set(s["death_colors"].values()) == {"bg-secondary"}       # under 10 wipe pulls: nobody is judged


@pytest.mark.parametrize("params", [{}, {"night": NIGHT_2}, {"night": NIGHT_2, "boss": ULATEK}, {"boss": ALTAR},
                                    {"night": "2026-01-01"}, {"tier_id": 999}])
def test_under_every_filter_the_route_answers_what_the_builder_returns(client, db, raid, params):
    """Whatever the filters, the route hands them to the builder (dashboard_context) and answers what it returns,
    as plain data. (The page's embedded stats and /dashboard/stats, once compared with it, are gone.)"""
    resp = client.get("/api/dashboard", params=params)
    assert resp.status_code == 200 and resp.headers["content-type"].startswith("application/json")
    assert db.info["difficulty_view"] == difficulty.MYTHIC   # the visitor's session, as the route's get_db left it
    assert resp.json() == dashboard_context(db, params.get("tier_id"), params.get("night"), params.get("boss"),
                                            DEFAULT_DEATH_LIMIT)


def test_a_boss_alone_and_a_night_without_logs(client, raid):
    """The two filters no other test asks for on their own: one boss, and a night without logs."""
    ids = {name: str(rid) for name, rid in raid.ids.items()}

    # A boss alone: the Altar's one pull, its deaths and its mechanic hit; every boss is still offered
    altar = client.get("/api/dashboard", params={"boss": ALTAR}).json()
    assert (altar["selected_boss"], altar["boss_names"], altar["selected_night"]) == (ALTAR, [NEK, ALTAR, ULATEK], "")
    assert altar["s"]["summary"] == {"nights": 1, "pulls": 1, "killed": "0/1", "raid_death_rate": "0.17"}
    assert altar["s"]["pulls"] == altar["s"]["wipe_pulls"] == {ids[n]: 1 for n in raid.everyone}
    assert altar["s"]["deaths"] == {ids["Ciri"]: 1, ids["Dario"]: 1}
    assert altar["s"]["death_rate"] == {ids[n]: (1.0 if n in ("Ciri", "Dario") else 0.0) for n in raid.everyone}
    assert altar["s"]["defs"] == altar["s"]["pots"] == {}                   # Anna's were on Nek, Edda's too late
    assert altar["s"]["def_rate"] == altar["s"]["pot_rate"] == {ids[n]: 0.0 for n in raid.everyone}   # rates: everyone
    assert altar["s"]["avoidable"] == {ids["Finn"]: 300_000}
    assert altar["s"]["avoidable_rate"] == {ids[n]: (300_000.0 if n == "Finn" else 0.0) for n in raid.everyone}
    assert altar["s"]["wipes_caused"] == {}                                 # the blamed viper was another boss

    # A night without logs: nothing to count and no boss to offer; the nights are still all of the tier's
    none = client.get("/api/dashboard", params={"night": "2026-01-01"}).json()
    assert (none["selected_night"], none["raid_nights"], none["boss_names"]) == ("2026-01-01", [NIGHT_2, NIGHT_1], [])
    assert none["s"]["summary"] == {"nights": 0, "pulls": 0, "killed": "0/0", "raid_death_rate": "—"}
    for key in ("pulls", "wipe_pulls", "deaths", "death_rate", "defs", "def_rate", "pots", "pot_rate", "avoidable",
                "avoidable_rate", "wipes_caused"):
        assert none["s"][key] == {}, key
    assert none["s"]["death_colors"] == {ids[n]: "bg-secondary" for n in raid.everyone}   # the roster, unjudged
    assert none["raiders"] == client.get("/api/dashboard").json()["raiders"]             # the roster isn't filtered


def test_dashboard_json_takes_the_page_s_filters(client, raid):
    ids = {name: str(rid) for name, rid in raid.ids.items()}

    # Another tier: its nights, its bosses, its pulls. The roster isn't filtered.
    last = client.get("/api/dashboard", params={"tier_id": raid.last.id}).json()
    assert (last["tier"]["id"], last["selected_tier_id"]) == (raid.last.id, raid.last.id)
    assert last["raid_nights"] == ["2026-07-02"] and last["boss_names"] == [NEK]
    assert last["s"]["summary"] == {"nights": 1, "pulls": 1, "killed": "1/1", "raid_death_rate": "—"}
    assert last["s"]["pulls"] == {ids[n]: 1 for n in raid.ten}
    assert last["raiders"] == client.get("/api/dashboard").json()["raiders"]

    # A night leaves only that evening's bosses in the dropdown; a boss narrows the stats to its pulls
    night = client.get("/api/dashboard", params={"night": NIGHT_2}).json()
    assert night["selected_night"] == NIGHT_2 and night["raid_nights"] == [NIGHT_2, NIGHT_1]
    assert night["boss_names"] == [NEK, ULATEK] and night["s"]["summary"]["pulls"] == 2
    both = client.get("/api/dashboard", params={"night": NIGHT_2, "boss": ULATEK}).json()
    assert both["boss_names"] == [NEK, ULATEK] and both["selected_boss"] == ULATEK
    assert both["s"]["pulls"] == {ids[n]: 1 for n in raid.everyone}
    assert both["s"]["deaths"] == {ids["Finn"]: 1, ids["Greta"]: 1}

    # No such tier: no stats, no nights or bosses to offer; the roster as it is
    none = client.get("/api/dashboard", params={"tier_id": 999}).json()
    assert (none["tier"], none["selected_tier_id"], none["s"], none["raid_nights"], none["boss_names"]) == (
        None, None, {}, [], [])

    # "Wipe at" (the cookie, app/death_limit.py) is read here too, from the rr_deaths cookie
    at_3 = client.get("/api/dashboard", cookies={"rr_deaths": "3"}).json()["s"]
    assert at_3["wipes_caused"] == {ids["Kira"]: 1}             # the viper lost the pull from the 3rd death on
    assert at_3["defs"] == {ids["Anna"]: 1, ids["Edda"]: 1}     # and Edda's defensive came before the 3rd
    assert client.get("/api/dashboard").json()["s"]["wipes_caused"] == {}


def test_the_json_is_plain_data(client, db, raid):
    """Both answers are what their builders return, and the builders return JSON's own types only: no database
    row, nothing lazy. The standard library serialises them unaided."""
    db.info["difficulty_view"] = difficulty.MYTHIC      # what get_db tells the page's session
    dashboard = dashboard_context(db, None, None, None, DEFAULT_DEATH_LIMIT)
    context = context_data(db)
    _assert_plain(dashboard)
    _assert_plain(context)
    assert json.dumps(dashboard) and json.dumps(context)
    assert client.get("/api/dashboard").json() == dashboard
    assert client.get("/api/context").json() == context
