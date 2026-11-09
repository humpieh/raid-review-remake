"""Audit stored deaths against Warcraft Logs' own Deaths events (ground truth).

For every pull: expected = first 5 (MAX_DEATH_LIMIT) deaths (a battle-rezzed player dying again too) per WCL dataType=Deaths
(plus Spirit of Redemption procs before the 5th, which WCL doesn't log as deaths and which don't count
toward the limit), stored = deaths table.
Should print pulls_ok == pulls. Every tracked guild by default; exits 1 on a mismatch.

    .venv\\Scripts\\python.exe scripts\\dev\\death_audit.py [--guild <id>]
"""
import os, sqlite3, sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.getcwd())
from app.guild_cli import current_db_path, per_guild
per_guild(__file__)
from app.config import DATA_DIR, settings
from app.death_limit import MAX_DEATH_LIMIT
from app.services.raider_names import current_name
from app.services import wcl_auth
from app.services.ingestion import SPIRIT_OF_REDEMPTION_BUFF_ID
from app.services.wcl import WCLClient
from app.services.wcl_cache import WCLCache

TOL_MS = 1500
db = sqlite3.connect(current_db_path())
renames = dict(db.execute("select old_name, new_name from raider_renames").fetchall())
wcl = WCLClient(settings.wcl_client_id, settings.wcl_client_secret,
                user_token=wcl_auth.get_user_token(), cache=WCLCache(DATA_DIR / "wcl_cache.db"))
summary, problems = Counter(), []
for rid, code, title in db.execute("select id, wcl_code, title from reports order by report_date").fetchall():
    actors = {a["id"]: a for a in wcl.fetch_report(code)["reportData"]["report"]["masterData"]["actors"]}
    fights = db.execute("select id, wcl_fight_id, boss_name, pull_number from fights where report_id=?", (rid,)).fetchall()
    fids = [f[1] for f in fights]
    with ThreadPoolExecutor(4) as pool:
        deaths = dict(zip(fids, pool.map(lambda f: wcl.fetch_all_deaths(code, [f]), fids)))
        sor = dict(zip(fids, pool.map(lambda f: wcl.fetch_buff_applications(code, [f], [SPIRIT_OF_REDEMPTION_BUFF_ID]), fids)))
    for fight_id, wfid, boss, pull in fights:
        evs = [(e["timestamp"], e["targetID"], False) for e in deaths[wfid]]
        for p in sor[wfid]:   # SoR proc = death; drop the angel's later death
            evs = [(t, x, s) for t, x, s in evs if not (x == p["targetID"] and 0 <= t - p["timestamp"] <= 20_000)]
            evs.append((p["timestamp"], p["targetID"], True))
        expected, n = [], 0
        # Sort by time only: same-millisecond deaths keep WCL's order, like the ingestion does.
        for t, x, is_sor in sorted((e for e in evs if actors.get(e[1], {}).get("type") == "Player"), key=lambda e: e[0]):
            expected.append((current_name(actors[x]["name"], renames), t))
            n += not is_sor
            if n == MAX_DEATH_LIMIT:
                break
        stored = db.execute("""select r.name, d.time_ms from deaths d join raiders r on r.id=d.raider_id
                               where d.fight_id=? order by d.time_ms""", (fight_id,)).fetchall()
        summary["pulls"] += 1
        ok = [n for n, _ in expected] == [n for n, _ in stored] and all(
            abs(a[1] - b[1]) <= TOL_MS for a, b in zip(expected, stored))
        summary["pulls_ok" if ok else "pulls_mismatch"] += 1
        if not ok:
            problems.append(f"  {title} | {boss} pull {pull}: expected {expected} stored {stored}")
print(dict(summary))
print("\n".join(problems[:30]))
sys.exit(1 if summary["pulls_mismatch"] else 0)
