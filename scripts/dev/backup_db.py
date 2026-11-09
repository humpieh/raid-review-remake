r"""Back up a guild's database and keep only that guild's newest backup.

Writes %LOCALAPPDATA%\RaidReviewLocal\backup-<guild>-YYYYMMDD-HHMMSS\raidreview.db using SQLite's
backup API (a consistent copy even while the app is open), then deletes that guild's older backup
folders. The owner wants exactly one backup kept per guild — no need to ask.

    .venv\Scripts\python.exe scripts\dev\backup_db.py [--guild <id>]     (every guild by default)
(reimport_all.py calls this automatically.)
"""
import os, re, shutil, sqlite3, sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.getcwd())
from app import guilds
from app.config import DATA_DIR


def backup(guild_id: str) -> Path:
    g = guilds.get(guild_id)
    target = DATA_DIR / f"backup-{guild_id}-{datetime.now():%Y%m%d-%H%M%S}"
    target.mkdir()
    src = sqlite3.connect(g.db_path)
    dst = sqlite3.connect(target / "raidreview.db")
    with dst:
        src.backup(dst)
    src.close()
    dst.close()
    old = [p for p in DATA_DIR.glob(f"backup-{guild_id}-*") if re.fullmatch(rf"backup-{re.escape(guild_id)}-\d{{8}}-\d{{6}}", p.name)]
    if g.is_default:   # from before there were several guilds
        old += [p for p in DATA_DIR.glob("backup-*") if re.fullmatch(r"backup-\d{8}-\d{6}", p.name)]
    for p in old:
        if p.is_dir() and p != target:
            shutil.rmtree(p)
    return target


if __name__ == "__main__":
    from app.guild_cli import per_guild
    gid = per_guild(__file__)
    print(f"backup: {backup(gid)} (older backups of {gid} removed)")
