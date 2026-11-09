"""Auto-import: periodically queue tracked guilds' new Warcraft Logs reports.

Runs in a background thread while the app is open. A report qualifies once it has
ended more than FINISHED_AFTER_MS ago (so a log still being recorded during raid
isn't imported half-way) and isn't imported or queued yet. Each guild has its own
on/off switch (guilds.json, app/guilds.py), off for a newly added guild.
"""
import logging
import threading
import time
from datetime import datetime
from typing import Optional

from app import guilds
from app.database import session_for
from app.models import Report
from app.services import wcl_auth
from app.services.import_queue import import_queue

logger = logging.getLogger(__name__)

CHECK_EVERY_S = 10 * 60
FIRST_CHECK_AFTER_S = 30
FINISHED_AFTER_MS = 30 * 60 * 1000


def is_enabled(guild_id: str) -> bool:
    g = guilds.get(guild_id)
    return bool(g and g.auto_import)


def set_enabled(guild_id: str, on: bool) -> None:
    guilds.update(guild_id, auto_import=bool(on))


class AutoImporter:
    def __init__(self):
        self.last_check: dict[str, datetime] = {}      # per guild
        self.last_queued: dict[str, list[str]] = {}
        self.last_error: dict[str, Optional[str]] = {}
        self._wake = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if not self._thread:
            self._thread = threading.Thread(target=self._run, name="auto-import", daemon=True)
            self._thread.start()

    def check_now(self) -> None:
        self._wake.set()

    def _run(self) -> None:
        self._wake.wait(FIRST_CHECK_AFTER_S)
        while True:
            self._wake.clear()
            for g in guilds.all_guilds():
                try:
                    self.check(g.id)
                except Exception as exc:   # never let the loop die
                    logger.exception("Auto-import check for %s failed", g.id)
                    self.last_error[g.id] = str(exc)
            self._wake.wait(CHECK_EVERY_S)

    def check(self, guild_id: str, now_ms: Optional[int] = None) -> list[str]:
        """Queue every finished, not-yet-imported report of this guild. Returns the codes queued."""
        if not is_enabled(guild_id):
            return []
        token = wcl_auth.get_user_token()
        if not token:
            return []
        from app.services.guild_logs import guild_reports
        reports = guild_reports(token, guild_id)["reports"]
        now_ms = now_ms or int(time.time() * 1000)
        with session_for(guild_id) as db:
            imported = {c for (c,) in db.query(Report.wcl_code).all()}
        busy = {j["code"] for j in import_queue.jobs(guild_id)}
        queued = []
        for r in sorted(reports, key=lambda r: r["startTime"]):   # oldest first
            if r["code"] in imported or r["code"] in busy:
                continue
            if now_ms - (r.get("endTime") or now_ms) < FINISHED_AFTER_MS:
                continue   # still being logged (or just finished)
            import_queue.enqueue(r["code"], r.get("title") or r["code"], guild=guild_id)
            queued.append(r["code"])
        self.last_check[guild_id], self.last_queued[guild_id] = datetime.now(), queued
        self.last_error[guild_id] = None
        if queued:
            logger.info("Auto-import (%s) queued %s", guild_id, queued)
        return queued

    def status(self, guild_id: str) -> dict:
        last = self.last_check.get(guild_id)
        return {
            "enabled": is_enabled(guild_id),
            "last_check": last.isoformat(timespec="seconds") if last else None,
            "last_queued": self.last_queued.get(guild_id, []),
            "last_error": self.last_error.get(guild_id),
        }


auto_importer = AutoImporter()
