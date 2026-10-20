"""Back up the DB (keeping only the newest backup), then re-import every report with the
current code (applies migrations first).

Use after changing ingestion or adding mechanics. Mostly served from the raw WCL cache,
so it's quick. Close the app first (see the dev notes).

    .venv\\Scripts\\python.exe scripts\\dev\\reimport_all.py
"""
import os, sys, time
sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from backup_db import backup
print(f"backup: {backup()} (older backups removed)")

from app.main import _migrate_db
from app.database import SessionLocal
from app.models import Report
from app.services.ingestion import ingest_report

_migrate_db()
with SessionLocal() as db:
    codes = [c for (c,) in db.query(Report.wcl_code).order_by(Report.report_date).all()]
    for code in codes:
        t0 = time.perf_counter()
        r = ingest_report(code, db, force=True)
        print(f"{code}: {r.title} — {len(r.fights)} pulls in {time.perf_counter() - t0:.1f}s")
