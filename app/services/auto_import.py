"""Auto-import: periodically queue the guild's new Warcraft Logs reports.

Runs in a background thread while the app is open. A report qualifies once it has
ended more than FINISHED_AFTER_MS ago (so a log still being recorded during raid
isn't imported half-way) and isn't imported or queued yet. The on/off switch is
stored in the data folder (settings.json) so it survives restarts.
"""
import json
import logging
import threading
import time
from datetime import datetime
from typing import Optional

from app.config import DATA_DIR
from app.database import SessionLocal
from app.models import Report
from app.services import wcl_auth
from app.services.import_queue import import_queue

logger = logging.getLogger(__name__)

SETTINGS_FILE = DATA_DIR / "settings.json"
CHECK_EVERY_S = 10 * 60
FIRST_CHECK_AFTER_S = 30
FINISHED_AFTER_MS = 30 * 60 * 1000


def _load() -> dict:
    try:
        return json.loads(SETTINGS_FILE.read_text())
    except (OSError, ValueError):
        return {}


def is_enabled() -> bool:
    return bool(_load().get("auto_import"))


def set_enabled(on: bool) -> None:
    settings = _load()
    settings["auto_import"] = bool(on)
    SETTINGS_FILE.write_text(json.dumps(settings, indent=1))


class AutoImporter:
    def __init__(self):
        self.last_check: Optional[datetime] = None
        self.last_queued: list[str] = []
        self.last_error: Optional[str] = None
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
            try:
                self.check()
            except Exception as exc:   # never let the loop die
                logger.exception("Auto-import check failed")
                self.last_error = str(exc)
            self._wake.wait(CHECK_EVERY_S)

    def check(self, now_ms: Optional[int] = None) -> list[str]:
        """Queue every finished, not-yet-imported guild report. Returns the codes queued."""
        if not is_enabled():
            return []
        token = wcl_auth.get_user_token()
        if not token:
            return []
        from app.routers.wcl import _fetch_my_reports   # lazy: avoid an import cycle
        reports = _fetch_my_reports(token)["reports"]
        now_ms = now_ms or int(time.time() * 1000)
        with SessionLocal() as db:
            imported = {c for (c,) in db.query(Report.wcl_code).all()}
        busy = {j["code"] for j in import_queue.jobs()}
        queued = []
        for r in sorted(reports, key=lambda r: r["startTime"]):   # oldest first
            if r["code"] in imported or r["code"] in busy:
                continue
            if now_ms - (r.get("endTime") or now_ms) < FINISHED_AFTER_MS:
                continue   # still being logged (or just finished)
            import_queue.enqueue(r["code"], r.get("title") or r["code"])
            queued.append(r["code"])
        self.last_check, self.last_queued, self.last_error = datetime.now(), queued, None
        if queued:
            logger.info("Auto-import queued %s", queued)
        return queued

    def status(self) -> dict:
        return {
            "enabled": is_enabled(),
            "last_check": self.last_check.isoformat(timespec="seconds") if self.last_check else None,
            "last_queued": self.last_queued,
            "last_error": self.last_error,
        }


auto_importer = AutoImporter()
