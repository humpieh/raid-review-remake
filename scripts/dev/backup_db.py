"""Back up the local database and keep only that newest backup.

Writes %LOCALAPPDATA%\\RaidReviewLocal\\backup-YYYYMMDD-HHMMSS\\raidreview.db using SQLite's
backup API (a consistent copy even while the app is open), then deletes every older
backup-* folder. The owner wants exactly one backup kept — no need to ask.

    .venv\\Scripts\\python.exe scripts\\dev\\backup_db.py
(reimport_all.py calls this automatically.)
"""
import os, shutil, sqlite3, sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.getcwd())
from app.config import DATA_DIR


def backup() -> Path:
    target = DATA_DIR / f"backup-{datetime.now():%Y%m%d-%H%M%S}"
    target.mkdir()
    src = sqlite3.connect(DATA_DIR / "raidreview.db")
    dst = sqlite3.connect(target / "raidreview.db")
    with dst:
        src.backup(dst)
    src.close()
    dst.close()
    for old in DATA_DIR.glob("backup-*"):
        if old.is_dir() and old != target:
            shutil.rmtree(old)
    return target


if __name__ == "__main__":
    print(f"backup: {backup()} (older backups removed)")
