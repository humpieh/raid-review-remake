"""Live mode: follow tonight's log pull by pull while raiding.

While on, a background thread queues an update of the live log (the newest guild log, still being
written to) every CHECK_EVERY_S, so each new Mythic pull shows up about a minute after it ends.
The guild's log list is read again every FIND_LOG_EVERY_S (a new log can be started mid-night).
Cost per hour without new pulls: ~2 points per update + ~4.5 per list read, ~175 points.

Not saved: a restart turns it off, and it turns itself off after IDLE_OFF_S without a new pull.
"""
import logging
import threading
import time
from datetime import datetime
from typing import Optional

from app.database import SessionLocal
from app.models import Report
from app.services import wcl_auth
from app.services.import_queue import import_queue

logger = logging.getLogger(__name__)

CHECK_EVERY_S = 60
FIND_LOG_EVERY_S = 5 * 60
LIVE_WITHIN_MS = 30 * 60 * 1000     # a log that ended longer ago than this isn't live
IDLE_OFF_S = 60 * 60


class LiveImporter:
    def __init__(self):
        self.enabled = False
        self.code: Optional[str] = None
        self.title: Optional[str] = None
        self.last_check: Optional[datetime] = None
        self.last_new_pull: Optional[datetime] = None   # or when switched on
        self.last_sync: Optional[datetime] = None       # last finished update of the live log
        self.pulls: Optional[int] = None                # its Mythic pulls after that update
        self.last_error: Optional[str] = None
        self._found_at = 0.0
        self._wake = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def set_enabled(self, on: bool) -> None:
        self.enabled = bool(on)
        if on:
            self.code, self._found_at, self.last_error = None, 0.0, None
            self.last_sync = self.pulls = None
            self.last_new_pull = datetime.now()
            if not self._thread:
                self._thread = threading.Thread(target=self._run, name="live-import", daemon=True)
                self._thread.start()
            self._wake.set()

    def _run(self) -> None:
        while True:
            self._wake.clear()
            if self.enabled:
                try:
                    self.check()
                except Exception as exc:   # never let the loop die
                    logger.exception("Live check failed")
                    self.last_error = str(exc)
            self._wake.wait(CHECK_EVERY_S)

    def note_new_pulls(self, n: int, total: Optional[int] = None) -> None:
        """Called when a live update finished: n new pulls, total Mythic pulls in the log now."""
        self.last_sync, self.pulls = datetime.now(), total
        if n:
            self.last_new_pull = datetime.now()

    def check(self, now: Optional[float] = None) -> Optional[str]:
        """Queue an import (first time) or update of the live log. Returns its code, if any."""
        now = now or time.time()
        if self.last_new_pull and (datetime.fromtimestamp(now) - self.last_new_pull).total_seconds() > IDLE_OFF_S:
            logger.info("Live mode off: no new pull for %d minutes", IDLE_OFF_S // 60)
            self.enabled = False
            return None
        token = wcl_auth.get_user_token()
        if not token:
            self.last_error = "Not signed in to Warcraft Logs."
            return None
        if not self.code or now - self._found_at > FIND_LOG_EVERY_S:
            from app.routers.wcl import _fetch_my_reports   # lazy: avoid an import cycle
            reports = _fetch_my_reports(token)["reports"]   # newest first
            live = next((r for r in reports if now * 1000 - (r.get("endTime") or 0) < LIVE_WITHIN_MS), None)
            self._found_at = now
            if live:
                self.code, self.title = live["code"], live.get("title") or live["code"]
        self.last_check, self.last_error = datetime.fromtimestamp(now), None
        if not self.code:
            return None
        with SessionLocal() as db:
            imported = db.query(Report.id).filter(Report.wcl_code == self.code).first() is not None
        import_queue.enqueue(self.code, self.title, update=imported, live=True)
        return self.code

    def status(self) -> dict:
        return {
            "enabled": self.enabled,
            "code": self.code,
            "title": self.title,
            "last_check": self.last_check.isoformat(timespec="seconds") if self.last_check else None,
            "last_new_pull": self.last_new_pull.isoformat(timespec="seconds") if self.last_new_pull else None,
            "last_sync": self.last_sync.isoformat(timespec="seconds") if self.last_sync else None,
            "pulls": self.pulls,
            "last_error": self.last_error,
        }


live_importer = LiveImporter()
