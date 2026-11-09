"""Discover a boss's ability IDs: everything that damaged / debuffed players, over all imported pulls.

First step when adding mechanics for a boss (see the dev notes, "Adding a boss mechanic").

    .venv\\Scripts\\python.exe scripts\\dev\\boss_abilities.py "Ula'tek"
"""
import os, sqlite3, sys
from collections import defaultdict
sys.path.insert(0, os.getcwd())
from app.guild_cli import current_db_path, per_guild
per_guild(__file__, fan_out=False)   # --guild <id>, else the guild the app shows
from app.config import DATA_DIR, settings
from app.services import wcl_auth
from app.services.wcl import WCLClient
from app.services.wcl_cache import WCLCache

BOSS = sys.argv[1]
db = sqlite3.connect(current_db_path())
wcl = WCLClient(settings.wcl_client_id, settings.wcl_client_secret,
                user_token=wcl_auth.get_user_token(), cache=WCLCache(DATA_DIR / "wcl_cache.db"))
T = """query($c:String!,$f:[Int]!,$dt:TableDataType!){reportData{report(code:$c){
  table(fightIDs:$f, dataType:$dt, hostilityType:Friendlies, viewBy:Ability)}}}"""
reports = db.execute("""select rp.wcl_code, group_concat(f.wcl_fight_id) from fights f join reports rp on rp.id=f.report_id
                        where f.boss_name=? group by rp.wcl_code""", (BOSS,)).fetchall()
agg = {"DamageTaken": defaultdict(lambda: [0, 0]), "Debuffs": defaultdict(lambda: [0, 0])}
for code, fids in reports:
    for dt in agg:
        data = wcl.query(T, {"c": code, "f": [int(x) for x in fids.split(",")], "dt": dt}, cache_report=code)
        data = data["reportData"]["report"]["table"]["data"]
        for e in data.get("entries") or data.get("auras") or []:
            a = agg[dt][(e["guid"], e["name"])]
            a[0] += e.get("total") or 0
            a[1] += e.get("hitCount") or e.get("totalUses") or 0
print(f"{BOSS}: {len(reports)} reports")
for dt, rows in agg.items():
    print(f"-- {dt}")
    for (guid, name), (total, n) in sorted(rows.items(), key=lambda kv: -(kv[1][0] or kv[1][1]))[:50]:
        print(f"   {guid:>8}  {name:34} total={total:<13} n={n}")
