"""Small helpers for WCL probes and checks, so a one-off script is a few lines (dev only, read-only).

As a module (run from the repo root with the venv's python, `sys.path` already holds the repo):

    from scripts.dev.wcltool import client, points, measure, fights, events
    w = client()                                   # the app's client: user token + the raw response cache
    with measure("damage taken, 10 pulls"):        # prints points spent and time taken
        ev = events(w, code, fids, "DamageTaken", 'target.type = "Player"')

From the command line:

    python scripts/dev/wcltool.py points                      # points spent this hour / limit
    python scripts/dev/wcltool.py fights "Ula'tek" [-n 10]    # latest pulls of a boss: code, fight id, kill/wipe, length
    python scripts/dev/wcltool.py events CODE FIGHT TYPE ["filter"] [--limit 5]   # count + first events, compact

Queries go through WCLClient, so anything fixed once a report is (events, tables) is cached; `measure`
reads rateLimitData before and after (that read itself costs nothing worth counting; 1 is subtracted).
"""
import json
import sqlite3
import sys
import time
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))   # the repo root, so it runs from anywhere
sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # names like Lolaé; the console codepage is cp1252

from app.config import DATA_DIR
from app.services import wcl_auth
from app.services.wcl import WCLClient
from app.services.wcl_cache import WCLCache

RATE_QUERY = "{ rateLimitData { pointsSpentThisHour limitPerHour } }"
EVENTS_QUERY = """
query Ev($code: String!, $fightIds: [Int]!, $dataType: EventDataType!, $filter: String, $startTime: Float) {
  reportData { report(code: $code) { events(fightIDs: $fightIds, dataType: $dataType, filterExpression: $filter,
                                            limit: 10000, startTime: $startTime) { data nextPageTimestamp } } }
}
"""


def client(max_in_flight: int = 2) -> WCLClient:
    return WCLClient("", "", user_token=wcl_auth.get_user_token(), cache=WCLCache(DATA_DIR / "wcl_cache.db"),
                     max_in_flight=max_in_flight)


def points(w: WCLClient) -> tuple[float, int]:
    r = w.query(RATE_QUERY)["rateLimitData"]
    return r["pointsSpentThisHour"], r["limitPerHour"]


@contextmanager
def measure(label: str, w: WCLClient | None = None):
    w = w or client()
    p0, t0 = points(w)[0], time.perf_counter()
    yield w
    print(f"{label}: {points(w)[0] - p0 - 1:.1f} points, {time.perf_counter() - t0:.1f} s")


def fights(boss: str, n: int = 10) -> list[tuple]:
    """[(report code, wcl fight id, kill, seconds)] — the latest n pulls of a boss in the app's database."""
    from app.guild_cli import current_db_path   # the guild the app shows, or RR_GUILD
    db = sqlite3.connect(f"file:{current_db_path().as_posix()}?mode=ro", uri=True)
    return db.execute("""select r.wcl_code, f.wcl_fight_id, f.is_kill, (f.end_time_ms - f.start_time_ms) / 1000
                         from fights f join reports r on r.id = f.report_id where f.boss_name = ?
                         order by r.report_date desc, f.start_time_ms desc limit ?""", (boss, n)).fetchall()


def events(w: WCLClient, code: str, fids: list[int], data_type: str, filt: str | None = None) -> list[dict]:
    """Every event of one type in these fights (paged, batched across fights, cached)."""
    return w._paged_events_per_fight(EVENTS_QUERY, {fid: {"code": code, "fightIds": [fid], "dataType": data_type, "filter": filt}
                                                    for fid in fids})


def main(argv: list[str]) -> None:
    if not argv or argv[0] == "points":
        spent, limit = points(client())
        print(f"{spent:.0f} / {limit} points this hour")
    elif argv[0] == "fights":
        n = int(argv[argv.index("-n") + 1]) if "-n" in argv else 10
        for code, fid, kill, s in fights(argv[1], n):
            print(code, fid, "kill" if kill else "wipe", f"{s // 60}:{s % 60:02d}")
    elif argv[0] == "events":
        limit = int(argv[argv.index("--limit") + 1]) if "--limit" in argv else 5
        args = [a for i, a in enumerate(argv) if a != "--limit" and (i == 0 or argv[i - 1] != "--limit")]
        code, fid, kind = args[1], int(args[2]), args[3]
        with measure(f"{kind} in {code}#{fid}") as w:
            ev = events(w, code, [fid], kind, args[4] if len(args) > 4 else None)
        print(len(ev), "events")
        for e in ev[:limit]:
            print(json.dumps(e, separators=(",", ":"))[:300])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
