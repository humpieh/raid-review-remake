"""Writes the made-up guild's answers for the guides' pictures (docs/guides.md, "Taking the pictures").

    uv run python scripts/dev/guides/preview_fixtures.py

The guild is invented: Dawnbreakers of Silvermoon, an officer called kestrel, six logs of December 2026, two
loggers. Nothing in it is real. The answers go to the folder raid-review-guides-preview/fixtures in the system's
temp folder, one folder per state; preview_server.py answers from them.

Each state is one scene of a guide. Those here are the Ingest page's; a guide for another page adds what that
page asks (its answers can be shaped after the ones in web/src/app/app.spec.ts).
"""

import json
import pathlib
import tempfile
from datetime import datetime, timedelta, timezone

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
                       "options": [{"id": 4, "name": "Heroic", "pulls": 312}, {"id": 5, "name": "Mythic", "pulls": 1043}]},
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

(FIXTURES / "states.txt").write_text("\n".join(f"{name}: {len(files)} answers" for name, files in STATES.items()), encoding="utf-8")
print("states:", ", ".join(STATES), "in", FIXTURES)
