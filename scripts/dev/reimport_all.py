r"""Back up a guild's DB (keeping only its newest backup), then re-import every report with the current code
(applies migrations first). Every tracked guild by default, one after another; --guild <id> for one.

Use after changing ingestion or adding mechanics. Mostly served from the raw WCL cache,
so it's quick. Close the app first (see the dev notes).

    .venv\Scripts\python.exe scripts\dev\reimport_all.py [--guild <id>]
"""
import os, sys, time
sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from app.guild_cli import per_guild
GUILD = per_guild(__file__)

from backup_db import backup
print(f"backup: {backup(GUILD)} (older backups of {GUILD} removed)")

from app.database import session_for
from app.db_setup import prepare_guild
from app.models import Report
from app.services.ingestion import ingest_report

prepare_guild(GUILD)
with session_for(GUILD) as db:
    codes = [c for (c,) in db.query(Report.wcl_code).order_by(Report.report_date).all()]
    for code in codes:
        t0 = time.perf_counter()
        r = ingest_report(code, db, force=True)
        print(f"{code}: {r.title} — {len(r.fights)} pulls in {time.perf_counter() - t0:.1f}s")
