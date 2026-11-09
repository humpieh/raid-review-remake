"""How an ability behaves on a boss: events per pull, players hit per instant, re-hit gaps,
time into the pull, tick vs direct. Use it to tell a mechanic apart from its look-alikes
(e.g. 2 players at once = a collision; ticks every 1 s = a DoT; 19-20 players = unavoidable).

    .venv\\Scripts\\python.exe scripts\\dev\\ability_patterns.py "Ula'tek" damage 1292403 1307635
    .venv\\Scripts\\python.exe scripts\\dev\\ability_patterns.py "Ula'tek" debuff 1307635
"""
import os, sqlite3, sys
from collections import Counter, defaultdict
sys.path.insert(0, os.getcwd())
from app.guild_cli import current_db_path, per_guild
per_guild(__file__, fan_out=False)   # --guild <id>, else the guild the app shows
from app.config import DATA_DIR, settings
from app.services import wcl_auth
from app.services.wcl import WCLClient
from app.services.wcl_cache import WCLCache

boss, kind, ids = sys.argv[1], sys.argv[2], [int(x) for x in sys.argv[3:]]
db = sqlite3.connect(current_db_path())
wcl = WCLClient(settings.wcl_client_id, settings.wcl_client_secret,
                user_token=wcl_auth.get_user_token(), cache=WCLCache(DATA_DIR / "wcl_cache.db"))
evs = defaultdict(list)
for code, fid, start in db.execute("""select rp.wcl_code, f.wcl_fight_id, f.start_time_ms from fights f
                                      join reports rp on rp.id=f.report_id where f.boss_name=?""", (boss,)):
    actors = {a["id"]: a for a in wcl.fetch_report(code)["reportData"]["report"]["masterData"]["actors"]}
    fetch = wcl.fetch_damage_taken_by_ability if kind == "damage" else wcl.fetch_debuff_applications
    for e in fetch(code, [fid], ids):
        if actors.get(e.get("targetID"), {}).get("type") == "Player":
            evs[e["abilityGameID"]].append((code, fid, e["timestamp"], e["targetID"], e["timestamp"] - start, bool(e.get("tick"))))
for aid, lst in evs.items():
    lst.sort()
    clusters, cur = [], []
    for e in lst:
        if cur and (e[1] != cur[-1][1] or e[2] - cur[-1][2] > 300):
            clusters.append(cur); cur = []
        cur.append(e)
    if cur: clusters.append(cur)
    per_target = defaultdict(list)
    for e in lst:
        per_target[(e[0], e[1], e[3])].append(e[2])
    gaps = Counter(round((b - a) / 500) * 0.5 for ts in per_target.values() for a, b in zip(ts, ts[1:]))
    into = sorted(x[4] / 1000 for x in lst)
    print(f"{kind} {aid}: events={len(lst)} ticks={sum(x[5] for x in lst)} pulls={len({(x[0], x[1]) for x in lst})} "
          f"instants={len(clusters)} players/instant={dict(sorted(Counter(len({x[3] for x in c}) for c in clusters).items()))} "
          f"re-hit gaps(s)={gaps.most_common(3)} time in pull min/median={into[0]:.0f}/{into[len(into) // 2]:.0f}s")
