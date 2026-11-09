"""--guild for the dev scripts (a database per guild, app/guilds.py).

    per_guild(__file__)                 # validate.py, death_audit.py, reimport_all.py, backup_db.py
        --guild <id>: that guild only. No --guild: the script runs once per tracked guild (a child process
        each, under a "=== <guild> ===" header) and exits with the worst exit code, so a FAIL in any guild
        fails the run.
    per_guild(__file__, fan_out=False)  # the probes (wcltool.py, improve_run.py, ...)
        --guild <id>, else the guild the app shows.

Call it before parsing arguments or opening the database: it takes --guild out of sys.argv and pins the guild
with RR_GUILD, which SessionLocal and current_db_path() follow.
"""
import os
import subprocess
import sys
from pathlib import Path

from app import guilds


def per_guild(script: str, fan_out: bool = True) -> str:
    argv = sys.argv[1:]
    if "--guild" in argv:
        i = argv.index("--guild")
        if i + 1 >= len(argv):
            sys.exit("--guild needs a guild id")
        gid = argv[i + 1]
        if guilds.get(gid) is None:
            sys.exit(f"Unknown guild {gid!r}. Tracked: {', '.join(g.id for g in guilds.all_guilds())}")
        del argv[i:i + 2]
        sys.argv = [sys.argv[0], *argv]
        os.environ["RR_GUILD"] = gid
        return gid
    if os.environ.get("RR_GUILD") or not fan_out:
        gid = guilds.current_id()
        os.environ["RR_GUILD"] = gid
        return gid
    all_ = guilds.all_guilds()
    if len(all_) == 1:
        os.environ["RR_GUILD"] = all_[0].id
        return all_[0].id
    codes = {}
    for g in all_:
        print(f"\n=== {guilds.label(g.id)} ({g.id}) ===", flush=True)
        codes[g.id] = subprocess.call([sys.executable, str(Path(script).resolve()), "--guild", g.id, *argv])
    print("\nGuilds: " + ", ".join(f"{gid} {'ok' if rc == 0 else f'FAILED (exit {rc})'}" for gid, rc in codes.items()))
    sys.exit(max(codes.values()))


def current_db_path() -> Path:
    """The SQLite file of the guild this process works on."""
    return guilds.current().db_path
