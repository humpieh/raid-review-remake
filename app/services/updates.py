"""Update notice for the installed app: once a day it asks GitHub for the latest release, and the sidebar shows
"Update available" with a link to it when that's newer than this version. Run from source it never checks
(a checkout updates with git pull). Nothing is downloaded or installed by itself."""
import json
import logging
import threading
import time
from datetime import datetime, timedelta
from typing import Optional

import httpx

from app import __version__
from app.config import DATA_DIR, FROZEN

logger = logging.getLogger(__name__)

RELEASES_API = "https://api.github.com/repos/roberthlombardi/raid-review-app/releases/latest"
RELEASES_PAGE = "https://github.com/roberthlombardi/raid-review-app/releases/latest"
CHECK_EVERY = timedelta(days=1)
STATE_FILE = DATA_DIR / "update_check.json"

_latest: Optional[dict] = None   # {"version", "url", "checked_at"} of the last check


def parse_version(text: str) -> Optional[tuple]:
    try:
        return tuple(int(p) for p in text.strip().lstrip("vV").split("."))
    except ValueError:
        return None


def available() -> Optional[dict]:
    """The newer release ({"version", "url"}), or None when this is the latest (or nothing is known yet)."""
    if not _latest:
        return None
    latest, current = parse_version(_latest.get("version", "")), parse_version(__version__)
    return _latest if latest and current and latest > current else None


def check(now: Optional[datetime] = None) -> None:
    """Asks GitHub, unless the last answer (kept in the data folder) is less than a day old."""
    global _latest
    now = now or datetime.now()
    try:
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if now - datetime.fromisoformat(state["checked_at"]) < CHECK_EVERY:
            _latest = state
            return
    except (OSError, ValueError, KeyError):
        pass
    try:
        resp = httpx.get(RELEASES_API, timeout=15, headers={
            "Accept": "application/vnd.github+json", "User-Agent": f"RaidReview/{__version__}"})
        resp.raise_for_status()
        data = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.info("Update check failed: %s", exc)
        return
    _latest = {"version": str(data.get("tag_name", "")).lstrip("vV"), "url": data.get("html_url") or RELEASES_PAGE,
               "checked_at": now.isoformat(timespec="seconds")}
    try:
        STATE_FILE.write_text(json.dumps(_latest), encoding="utf-8")
    except OSError:
        logger.exception("Couldn't save the update check")


def start() -> None:
    """Background check for the installed app: at startup, then every few hours (GitHub is asked once a day)."""
    if not FROZEN:
        return

    def loop():
        while True:
            check()
            time.sleep(6 * 3600)

    threading.Thread(target=loop, daemon=True, name="update-check").start()
