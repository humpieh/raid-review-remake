"""Writes the made-up guild's answers for the guides' pictures (docs/guides.md, "Taking the pictures").

    uv run python scripts/dev/guides/preview_fixtures.py

The guild is invented: Dawnbreakers of Silvermoon, an officer called kestrel, six logs of December 2026, two
loggers. Nothing in it is real. The answers go to the folder raid-review-guides-preview/fixtures in the system's
temp folder, one folder per state; preview_server.py answers from them.

Each state is one scene of a guide. Those here are the Ingest page's, and `start` the site as it opens (the
Dashboard page, full); a guide for another page adds what that page asks (its answers can be shaped after the ones
in web/src/app/app.spec.ts).
"""

import json
import pathlib
import sys
import tempfile
import zlib
from datetime import datetime, timedelta, timezone

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))   # the repository: the boss names come from the app
from app.mechanics import RAID_ORDER, boss_order_key   # noqa: E402

WORK = pathlib.Path(tempfile.gettempdir()) / "raid-review-guides-preview"
FIXTURES = WORK / "fixtures"
GUILD = "dawn"
ZONE = "The Venomous Abyss"
CET = timezone(timedelta(hours=1))
FAILED = "Warcraft Logs did not answer."


def at(day, clock):
    return int(datetime.strptime(day + " " + clock, "%Y-%m-%d %H:%M").replace(tzinfo=CET).timestamp() * 1000)


MYTHIC_HEROIC = dict(mythic=True, heroic=True, lower=False)
HEROIC = dict(mythic=False, heroic=True, lower=False)
MYTHIC = dict(mythic=True, heroic=False, lower=False)
EASIER = dict(mythic=False, heroic=False, lower=True)
LOGS = [
    dict(code="A7KpQ2mXz9LwaB3d", title="Mythic progress - 20 December", start=at("2026-12-20", "19:02"), owner="Thaldris", kinds=MYTHIC_HEROIC),
    dict(code="Ht4Rc8NvB1yJk6Ze", title="Heroic clear - 17 December", start=at("2026-12-17", "19:00"), owner="Emberfox", kinds=HEROIC),
    dict(code="Qw9Ls3Fg7Dmx2Pba", title="Raid night - 13 December", start=at("2026-12-13", "19:04"), owner="Thaldris", kinds=MYTHIC),
    dict(code="Ze5Kj2Xc8Tbn4Whv", title="Mythic progress - 10 December", start=at("2026-12-10", "19:01"), owner="Emberfox", kinds=MYTHIC_HEROIC),
    dict(code="Yb3Gq6Mr1Dzk7Nfa", title="Heroic clear - 6 December", start=at("2026-12-06", "19:00"), owner="Thaldris", kinds=HEROIC),
    dict(code="Cu8Hw4Te9Xvs5Jkl", title="Raid night - 3 December", start=at("2026-12-03", "19:03"), owner="Emberfox", kinds=EASIER),
]
L0, L1, L2, L3, L4, L5 = LOGS


def report(log, imported=False, job=None, kinds="as is"):
    return dict(code=log["code"], title=log["title"], start_time=log["start"], zone=ZONE, owner=log["owner"], guild=GUILD,
                imported=imported, job=job, kinds=log["kinds"] if kinds == "as is" else kinds)


def job(log, status, message="", update=False, new_pulls=0):
    return dict(code=log["code"], title=log["title"], status=status, message=message, update=update, live=False,
                new_pulls=new_pulls, guild=GUILD)


def context(live=False, auto=False):
    return {
        "guild": {"id": GUILD, "label": "Dawnbreakers"},
        "guilds": [{"id": GUILD, "label": "Dawnbreakers", "server": "Silvermoon", "region": "EU", "wcl_id": 123456,
                    "live": live, "auto": auto}],
        "difficulty": {"current": 5, "name": "Mythic",
                       "options": [{"id": 4, "name": "Heroic", "pulls": pulls_of("Heroic")},
                        {"id": 5, "name": "Mythic", "pulls": pulls_of("Mythic")}]},
        "tiers": [{"id": 7, "name": ZONE, "wcl_zone_id": 243, "is_current": True}],
        "officer": {"username": "kestrel", "is_admin": False},
    }


def points(spent=78):
    return {"limit": 1000, "spent": spent, "resets_at": "2027-01-02T22:30:00+01:00"}


EMPTY = {"jobs": [], "waitingForWcl": None}
STATES = {}


def write(state, answers):
    folder = FIXTURES / state
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.iterdir():
        old.unlink()
    for name, data in answers.items():
        text = data if name.endswith(".delay") else json.dumps(data, ensure_ascii=False, indent=1)
        (folder / name).write_text(text, encoding="utf-8")
    STATES[state] = sorted(answers)


def reports_list(*reports, **extra):
    return dict({"signed_in": True, "user": "kestrel", "guild": "Dawnbreakers", "reports": list(reports)}, **extra)


# The made-up guild as the Dashboard shows it: the roster, each night's pulls per difficulty, and how a raider
# plays. Every number the Dashboard and the sidebar's two buttons say is counted from PULLS, as the site counts
# the stored pulls (app/routers/dashboard.py, docs/api/dashboard.md); the answer's shape is DASHBOARD's in
# web/src/app/app.spec.ts, so a night or a boss picked in the filter bar narrows the same numbers.
NEK, SENTINELS, EXPLORERS, VASHNIK, SSZORAK, FANGS, ALTAR, ULATEK = RAID_ORDER[ZONE]
TIER = {"id": 7, "name": ZONE, "wcl_zone_id": 243, "is_current": True, "start_date": None, "end_date": None}
# The roster as the site lists it: by role (tank, healer, dps), then by name. Every name is invented.
ROSTER = (
    ("Brackle", "tank", "Paladin", "Protection"), ("Marrowick", "tank", "Death Knight", "Blood"),
    ("Oxbellow", "tank", "Warrior", "Protection"),
    ("Brookwind", "healer", "Shaman", "Restoration"), ("Glowcap", "healer", "Evoker", "Preservation"),
    ("Hushbell", "healer", "Priest", "Discipline"), ("Mosslight", "healer", "Druid", "Restoration"),
    ("Petalwhisk", "healer", "Priest", "Holy"),
    ("Bramblewick", "dps", "Druid", "Balance"), ("Cindermoth", "dps", "Mage", "Arcane"),
    ("Duskmere", "dps", "Warlock", "Destruction"), ("Emberlark", "dps", "Evoker", "Devastation"),
    ("Fennrel", "dps", "Mage", "Fire"), ("Ferndapple", "dps", "Hunter", "Beast Mastery"),
    ("Grimblet", "dps", "Rogue", "Assassination"), ("Poxley", "dps", "Warlock", "Affliction"),
    ("Quillhart", "dps", "Warrior", "Arms"), ("Rasket", "dps", "Rogue", "Outlaw"),
    ("Rookthorn", "dps", "Death Knight", "Unholy"), ("Sablequill", "dps", "Hunter", "Marksmanship"),
    ("Stormpetal", "dps", "Shaman", "Elemental"), ("Vexley", "dps", "Demon Hunter", "Havoc"),
    ("Windripple", "dps", "Monk", "Windwalker"),
)
HIDDEN = (("Lightrivet", "healer", "Monk", "Mistweaver"), ("Sunkettle", "dps", "Hunter", "Survival"))   # who left
ABSENT = {"2026-12-10": ("Petalwhisk", "Quillhart", "Windripple"), "2026-12-13": ("Rookthorn", "Sablequill"),
          "2026-12-20": ("Brackle", "Grimblet", "Stormpetal")}     # not there that night
LINEUP = 20          # a Mythic pull fields twenty: with more present, the bench turns over from boss to boss
MIN_PULLS = 10       # wipe pulls before deaths per pull is colour-ranked (MIN_PULLS_FOR_RANKING)
# Each night's pulls per difficulty, most recent first, boss: kills, wipes, and wipes lost to a wipe trigger (orbs
# on the Altar, vipers on Ula'tek). Mythic, the nights of the Mythic logs: the first six bosses recleared, the Altar
# first killed on 13 December, Ula'tek still open. Heroic, the two clears and the Heroic pulls of the mixed logs: a
# state that shows Heroic needs them (the difficulty is the visitor's session's, so that is another state).
PULLS = {
    "Mythic": {
        "2026-12-20": {NEK: (1, 0, 0), SENTINELS: (1, 0, 0), EXPLORERS: (1, 0, 0), VASHNIK: (1, 0, 0),
                       SSZORAK: (1, 2, 0), FANGS: (1, 1, 0), ALTAR: (2, 3, 1), ULATEK: (0, 38, 15)},
        "2026-12-13": {NEK: (1, 0, 0), SENTINELS: (1, 0, 0), EXPLORERS: (1, 0, 0), VASHNIK: (1, 1, 0),
                       SSZORAK: (1, 0, 0), FANGS: (1, 0, 0), ALTAR: (1, 29, 9), ULATEK: (0, 6, 2)},
        "2026-12-10": {NEK: (1, 0, 0), SENTINELS: (1, 0, 0), EXPLORERS: (1, 0, 0), VASHNIK: (1, 0, 0),
                       SSZORAK: (1, 0, 0), FANGS: (1, 1, 0), ALTAR: (0, 38, 12)},
    },
    "Heroic": {
        "2026-12-20": {boss: (1, 0, 0) for boss in RAID_ORDER[ZONE]},
        "2026-12-17": {**{boss: (1, 0, 0) for boss in RAID_ORDER[ZONE]}, FANGS: (1, 1, 0), ALTAR: (1, 1, 1)},
        "2026-12-10": {ALTAR: (1, 0, 0), ULATEK: (1, 2, 1)},
        "2026-12-06": {**{boss: (1, 0, 0) for boss in RAID_ORDER[ZONE]}, ULATEK: (1, 1, 1)},
    },
}
# How a raider plays, by role: their share of the deaths a wipe pull counts (at the agreed rule of two: under two in
# twenty per pull), the defensives and the potions they use per pull, the avoidable damage they take per pull and
# their share of the blamed pulls. Each lies between its two numbers, by name.
TRAITS = {
    "tank": ((0.02, 0.10), (1.6, 2.6), (0.3, 0.7), (0, 5_000), (0.00, 0.04)),
    "healer": ((0.02, 0.11), (0.6, 1.3), (0.2, 0.5), (1_000, 40_000), (0.00, 0.08)),
    "dps": ((0.02, 0.20), (0.2, 0.9), (0.2, 0.7), (4_000, 120_000), (0.05, 0.35)),
}



def pulls_of(difficulty):
    """What the sidebar's button for a difficulty says: the guild's pulls on it, counted from PULLS."""
    return sum(kills + wipes for pulls in PULLS[difficulty].values() for kills, wipes, _ in pulls.values())


# 1. The page as it opens the day after a raid: two new logs, one still being read, one that failed, two imported.
new_list = reports_list(
    report(L0), report(L1), report(L2, kinds=None),
    report(L3, job=job(L3, "failed", FAILED)), report(L4, imported=True), report(L5, imported=True))
write("new", {
    "GET__api_context.json": context(),
    "GET__wcl_reports.json": new_list,
    "GET__wcl_reports__refresh_true.json": new_list,
    "POST__wcl_reports_check.json": {"kinds": {L2["code"]: L2["kinds"]}, "checked": 1},
    "POST__wcl_reports_check.delay": "1.5",
    "GET__wcl_points.json": points(),
    "GET__wcl_live.json": {"enabled": False},
    "GET__wcl_auto-import.json": {"enabled": False},
    "GET__wcl_import_status.json": EMPTY,
    "POST__wcl_import_run.json": EMPTY,
})

# 2. An import running: five logs were queued, two are in, the third is being read.
running_jobs = [job(L5, "done"), job(L4, "done"), job(L0, "running"), job(L1, "queued"), job(L2, "queued")]
running_status = {"jobs": running_jobs, "waitingForWcl": None}
write("running", {
    "GET__api_context.json": context(),
    "GET__wcl_reports.json": reports_list(
        report(L0, job=running_jobs[2]), report(L1, job=running_jobs[3]), report(L2, job=running_jobs[4], kinds=None),
        report(L3, job=job(L3, "failed", FAILED)), report(L4, imported=True, job=running_jobs[1]),
        report(L5, imported=True, job=running_jobs[0])),
    "GET__wcl_points.json": points(212),
    "GET__wcl_live.json": {"enabled": False},
    "GET__wcl_auto-import.json": {"enabled": False},
    "GET__wcl_import_status.json": running_status,
    "POST__wcl_import_run.json": running_status,
})

# 3. The run is over: four logs came in, one failed. The queue first tells the finished jobs, then that it is
#    empty; the page then says it has collected them, and is answered with how the run ended.
finished_jobs = [job(L5, "done"), job(L4, "done"), job(L0, "done"), job(L1, "failed", FAILED), job(L2, "done")]
write("done", {
    "GET__api_context.json": context(),
    "GET__wcl_reports.json": reports_list(
        report(L0, imported=True), report(L1, job=job(L1, "failed", FAILED)), report(L2, imported=True),
        report(L3, job=job(L3, "failed", FAILED)), report(L4, imported=True), report(L5, imported=True)),
    "GET__wcl_points.json": points(470),
    "GET__wcl_live.json": {"enabled": False},
    "GET__wcl_auto-import.json": {"enabled": False},
    "GET__wcl_import_status.json": [{"jobs": finished_jobs, "waitingForWcl": None}, EMPTY],
    "POST__wcl_import_run.json": {"jobs": finished_jobs, "waitingForWcl": None},
    "POST__wcl_import_finish.json": {"done": 4, "failed": 1, "reload": False},
})

# 4. Both switches on.
write("switches", {
    "GET__api_context.json": context(live=True, auto=True),
    "GET__wcl_reports.json": reports_list(
        report(L0), report(L1), report(L2, kinds=EASIER), report(L3, imported=True), report(L4, imported=True),
        report(L5, imported=True)),
    "GET__wcl_points.json": points(35),
    "GET__wcl_live.json": {"enabled": True, "code": L0["code"], "title": L0["title"],
                           "last_check": "2027-01-02T21:04:00+01:00"},
    "GET__wcl_auto-import.json": {"enabled": True, "last_check": "2027-01-02T21:10:00+01:00",
                                  "last_queued": [L1["title"], L2["title"]]},
    "GET__wcl_import_status.json": EMPTY,
    "POST__wcl_import_run.json": EMPTY,
})

# 5. Warcraft Logs is out of points for this hour: the list is the old one.
until = "2027-01-02T21:40:00+01:00"
write("waiting", {
    "GET__api_context.json": context(),
    "GET__wcl_reports.json": reports_list(report(L0), report(L1), report(L2, kinds=None), report(L3, imported=True),
                                         report(L4, imported=True), report(L5, imported=True),
                                         waiting_for_wcl=until),
    "GET__wcl_points.json": {"limit": None, "spent": None, "resets_at": until},
    "GET__wcl_live.json": {"enabled": False},
    "GET__wcl_auto-import.json": {"enabled": False},
    "GET__wcl_import_status.json": {"jobs": [], "waitingForWcl": until},
    "POST__wcl_import_run.json": {"jobs": [], "waitingForWcl": until},
})

# 6. Not signed in to Warcraft Logs.
write("signin", {
    "GET__api_context.json": context(),
    "GET__wcl_reports.json": {"signed_in": False},
    "GET__wcl_import_status.json": EMPTY,
    "POST__wcl_import_run.json": EMPTY,
})

# 7. The Warcraft Logs account is not in the guild.
write("guild-missing", {
    "GET__api_context.json": context(),
    "GET__wcl_reports.json": {"signed_in": True, "user": "kestrel", "guild_missing": "Dawnbreakers"},
    "GET__wcl_points.json": points(12),
    "GET__wcl_live.json": {"enabled": False},
    "GET__wcl_auto-import.json": {"enabled": False},
    "GET__wcl_import_status.json": EMPTY,
    "POST__wcl_import_run.json": EMPTY,
})

# 8. The site as it opens: the Dashboard, full, for the "Start here" guide. Every number is counted from PULLS the way
#    the site counts the stored pulls (app/routers/dashboard.py, docs/api/dashboard.md; the shape is DASHBOARD's in
#    web/src/app/app.spec.ts), so a night or a boss picked in the filter bar narrows the same numbers.


def roll(name, salt=""):
    """A number from 0 to 1 out of a name and a salt: the same at every run (hash() of a str is not)."""
    return zlib.crc32(f"{name} {salt}".encode()) % 1000 / 1000


def trait(raider, k):
    low, high = TRAITS[raider["role"]][k]
    return low + (high - low) * roll(raider["name"], k)


def split(total, weights):
    """A count in whole parts by the weights, the largest remainders first: the parts add up to it."""
    shares = [total * w / sum(weights) for w in weights]
    parts = [int(share) for share in shares]
    largest = sorted(range(len(parts)), key=lambda i: shares[i] - parts[i], reverse=True)[: total - sum(parts)]
    return [part + (i in largest) for i, part in enumerate(parts)]


def add(counts, rid, n):
    if n:
        counts[rid] = counts.get(rid, 0) + n


def dashboard(difficulty="Mythic", night=None, boss=None):
    """GET /api/dashboard's answer under the page's filters (tier_id, night, boss): every number counted from
    PULLS the way the site counts the stored pulls (app/routers/dashboard.py), the per-raider maps keyed by raider
    id as a string."""
    roster = [dict(id=i, name=n, role=role, class_name=cls, spec_name=spec, is_active=True)
              for i, (n, role, cls, spec) in enumerate(ROSTER, 1)]
    hidden = [dict(id=i, name=n, role=role, class_name=cls, spec_name=spec, is_active=False)
              for i, (n, role, cls, spec) in enumerate(HIDDEN, len(ROSTER) + 1)]
    s = {key: {} for key in ("pulls", "wipe_pulls", "deaths", "defs", "pots", "avoidable", "wipes_caused")}
    fights = []
    for n, pulls in PULLS[difficulty].items():
        if night and n != night:
            continue
        present = [r for r in roster if r["name"] not in ABSENT.get(n, ())]
        for place, (b, (kills, wipes, lost)) in enumerate(pulls.items()):
            if boss and b != boss:
                continue
            fights += [(n, b, kills)] * (kills + wipes)
            benched = {present[(j + place) % len(present)]["id"] for j in range(len(present) - LINEUP)}
            lined = [r for r in present if r["id"] not in benched]
            # A wipe pull counts at most its first two deaths: they fall to whoever dies often, and to some bosses
            # more than to others.
            luck = lambda r: 0.5 + roll(r["name"], b)
            deaths = split(round(wipes * (1.6 + 0.4 * roll(b, n))), [trait(r, 0) * luck(r) for r in lined])
            for r, dead in zip(lined, deaths):
                rid = str(r["id"])
                add(s["pulls"], rid, kills + wipes)
                add(s["wipe_pulls"], rid, wipes)
                add(s["deaths"], rid, dead)
                add(s["defs"], rid, round((kills + wipes) * trait(r, 1)))
                add(s["pots"], rid, round((kills + wipes) * trait(r, 2)))
                add(s["avoidable"], rid, round((kills + wipes) * trait(r, 3) * luck(r)))
                add(s["wipes_caused"], rid, round(lost * trait(r, 4) * luck(r)))
    per_pull = lambda key: {rid: s[key].get(rid, 0) / n for rid, n in s["pulls"].items()}
    s["death_rate"] = {rid: s["deaths"].get(rid, 0) / n for rid, n in s["wipe_pulls"].items()}
    s["def_rate"], s["pot_rate"], s["avoidable_rate"] = (per_pull(key) for key in ("defs", "pots", "avoidable"))
    # Deaths per wipe pull against the raid's: the worst fifth red, the next third yellow, the rest green; under
    # MIN_PULLS wipe pulls grey, not judged.
    ranked = sorted((rid for rid, n in s["wipe_pulls"].items() if n >= MIN_PULLS),
                    key=lambda rid: s["death_rate"][rid], reverse=True)
    red, yellow = max(1, round(len(ranked) * 0.20)), max(1, round(len(ranked) * 0.50))
    s["death_colors"] = {str(r["id"]): "bg-secondary" for r in roster}
    for rank, rid in enumerate(ranked):
        s["death_colors"][rid] = ("bg-success" if not s["death_rate"][rid] else "bg-danger" if rank < red
                                  else "bg-warning" if rank < yellow else "bg-success")
    wiped = sum(s["wipe_pulls"].values())
    s["summary"] = {"nights": len({n for n, _, _ in fights}), "pulls": len(fights),
                    "killed": f"{len({b for _, b, k in fights if k})}/{len({b for _, b, _ in fights})}",
                    "raid_death_rate": f"{sum(s['deaths'].values()) / wiped:.2f}" if wiped else "—"}
    s = {key: s[key] for key in ("deaths", "defs", "pots", "pulls", "wipe_pulls", "death_rate", "def_rate", "pot_rate",
                                 "avoidable", "avoidable_rate", "wipes_caused", "death_colors", "summary")}
    # The night dropdown keeps the tier's every night; the boss dropdown narrows to the night's bosses.
    shown = [n for n in PULLS[difficulty] if not night or n == night]
    bosses = sorted({b for n in shown for b in PULLS[difficulty][n]}, key=boss_order_key)
    return {"tier": TIER, "all_tiers": [TIER], "selected_tier_id": TIER["id"], "raiders": roster,
            "hidden_raiders": hidden, "s": s, "min_pulls": MIN_PULLS, "raid_nights": list(PULLS[difficulty]),
            "selected_night": night or "", "boss_names": bosses, "selected_boss": boss or ""}


write("start", {
    "GET__api_context.json": context(),
    "GET__wcl_import_status.json": EMPTY,
    "POST__wcl_import_run.json": EMPTY,
    "GET__api_dashboard.json": dashboard(),
    "GET__api_dashboard__tier_id_7.json": dashboard(),     # the address naming the tier, the only one: the same page
    **{f"GET__api_dashboard__night_{n}.json": dashboard(night=n) for n in PULLS["Mythic"]},
    **{f"GET__api_dashboard__boss_{b}.json": dashboard(boss=b) for b in RAID_ORDER[ZONE]},
    **{f"POST__raiders_{i}_reactivate.json": {"ok": True}
       for i in range(len(ROSTER) + 1, len(ROSTER) + len(HIDDEN) + 1)},     # a hidden raider brought back
})

(FIXTURES / "states.txt").write_text("\n".join(f"{name}: {len(files)} answers" for name, files in STATES.items()), encoding="utf-8")
print("states:", ", ".join(STATES), "in", FIXTURES)
