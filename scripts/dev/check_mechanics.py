"""Print every boss's Mechanics table and check each raider's Mechanics tab agrees with it.

Needs the app running (it reads the raider pages from http://127.0.0.1:47820).

    .venv\\Scripts\\python.exe scripts\\dev\\check_mechanics.py
"""
import os, re, sys
import httpx
sys.path.insert(0, os.getcwd())
from app.guild_cli import per_guild
per_guild(__file__, fan_out=False)   # the app's pages show the guild picked there: check that one
from app.database import SessionLocal
from app.mechanics import BOSS_MECHANICS
from app.models import Tier
from app.routers.mechanics import _mechanic_rows

db = SessionLocal()
tier = db.query(Tier).filter(Tier.is_current == True).first()
fmt = lambda n: "—" if n is None else str(n)
mismatch = 0
for boss, ms in BOSS_MECHANICS.items():
    rows = _mechanic_rows(db, tier.id, boss)
    print(f"\n== {boss} ({len(rows)} players)")
    print(f"{'Player':14}{'Pulls':>6}" + "".join(f"{m.label[:22]:>24}" for m in ms))
    for r in sorted(rows, key=lambda r: -r["total"])[:8]:
        print(f"{r['raider'].name:14}{r['pulls']:>6}" + "".join(f"{fmt(r['counts'][m.key]):>24}" for m in ms))
    print("  column totals:", {m.label: sum(r["counts"][m.key] or 0 for r in rows) for m in ms})
    for r in rows:
        html = httpx.get(f"http://127.0.0.1:47820/raiders/{r['raider'].id}?tier_id={tier.id}", timeout=30).text
        pane = re.search(r'id="mechanicsTab".*?<!-- Tool Usage -->', html, re.S).group(0)
        boss_html = re.escape(boss.replace("'", "&#39;"))
        tab = sum(len(re.findall(r'class="mech-hit"', g)) for g in re.findall(
            rf'<tbody class="mech-group" data-boss="{boss_html}"[^>]*>.*?</tbody>\s*</table>', pane, re.S))
        cols = sum(n or 0 for n in r["counts"].values())   # the tab lists a two-column hit under both
        if tab != cols:
            mismatch += 1
            print("  MISMATCH", r["raider"].name, tab, cols)
print(f"\nraider tab vs page mismatches: {mismatch}")
