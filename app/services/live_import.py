"""Live mode: follow tonight's log pull by pull while raiding.

While on, a background thread queues an update of the live log (the newest guild log, still being
written to) every CHECK_EVERY_S, so each new Mythic pull shows up about 20 seconds after it ends when a
page is open (the hosted site's minute trigger does the same when nobody has a page open).
The guild's log list is read again every FIND_LOG_EVERY_S (a new log can be started mid-night).
Cost per hour without new pulls: ~2 points per update + ~4.5 per list read, ~415 points.

Faster: WoW's combat log (settings.wow_logs_dir) is read every WATCH_EVERY_S. When a Mythic raid
pull ends there, updates follow RETRY_AFTER_S after it until WCL has the pull (the guild's uploader
sends it within ~1 s), so it shows up in seconds. At most ~2 points per retry.

Per guild (owner, 2026-11-09): each tracked guild has its own switch and several can be live at once (each
~415 points/hour). One thread and one combat-log reader serve them all; a pull ending in your combat log brings
every live guild's updates forward (the guild you're raiding with finds it, the others run out of retries:
~2 points each).

Not saved: a restart turns it off, and it turns itself off after IDLE_OFF_S without a new pull.

Hosted (app/store.py): no thread outlives a request there, so each guild's switch and timing live in the
storage, and whoever's turn it is moves them on (LiveImports.check_due): the minute trigger
(app/routers/system.py) or a page's poll (app/routers/wcl.py). The installed app's combat-log watcher
reports a pull that just ended (POST /wcl/live/pull-ended), and every guild in live mode looks for it on
Warcraft Logs seconds later.
"""
import logging
import threading
import time
from datetime import datetime, timezone
from typing import Optional

from app.config import settings
from app import guilds, store
from app.database import session_for
from app.models import Report
from app.services import wcl_auth
from app.services.combat_log import CombatLogTail
from app.services.import_queue import import_queue

logger = logging.getLogger(__name__)

CHECK_EVERY_S = 20
FIND_LOG_EVERY_S = 5 * 60
LIVE_WITHIN_MS = 30 * 60 * 1000     # a log that ended longer ago than this isn't live
IDLE_OFF_S = 60 * 60
WATCH_EVERY_S = 2
RETRY_AFTER_S = (3, 8, 15, 30, 45)   # after a pull ends in the combat log, until WCL has it
_STATE_KEY = "live:{}"               # hosted: each guild's live state, among the storage's settings


def _shown(when: Optional[datetime]) -> Optional[str]:
    """A moment as the pages show it: with its zone (the desktop app's are local time, a server's are UTC)."""
    return when.astimezone().isoformat(timespec="seconds") if when else None


class LiveImporter:
    """Live mode for one guild. Driven by LiveImports' thread (which reads the combat log)."""

    def __init__(self, guild_id: str):
        self.guild = guild_id
        self.enabled = False
        self.code: Optional[str] = None
        self.title: Optional[str] = None
        self.last_check: Optional[datetime] = None
        self.last_new_pull: Optional[datetime] = None   # or when switched on
        self.last_sync: Optional[datetime] = None       # last finished update of the live log
        self.pulls: Optional[int] = None                # its Mythic pulls after that update
        self.last_error: Optional[str] = None
        self._found_at = 0.0
        self._next_check = 0.0                       # the every-20-seconds update
        self._retry_at: list[float] = []             # updates after a pull ended in the combat log
        self._ended_at: Optional[float] = None       # when it ended (for the log line once found)

    def set_enabled(self, on: bool) -> None:
        self.enabled = bool(on)
        if on:
            self.code, self._found_at, self.last_error = None, 0.0, None
            self.last_sync = self.pulls = None
            self.last_new_pull = datetime.now()
            self._next_check, self._retry_at, self._ended_at = 0.0, [], None
        self._keep()

    # --- Hosted: the state lives in the storage, and every server's turn starts where the last one stopped ---

    def _saved(self) -> dict:
        return {"enabled": self.enabled, "code": self.code, "title": self.title,
                "last_check": self.last_check.isoformat(timespec="seconds") if self.last_check else None,
                "last_new_pull": self.last_new_pull.isoformat(timespec="seconds") if self.last_new_pull else None,
                "last_sync": self.last_sync.isoformat(timespec="seconds") if self.last_sync else None,
                "pulls": self.pulls, "last_error": self.last_error,
                "found_at": self._found_at, "next_check": self._next_check,
                "retry_at": self._retry_at, "ended_at": self._ended_at}

    def _restore(self, saved: dict) -> None:
        when = lambda text: datetime.fromisoformat(text) if text else None
        self.enabled = bool(saved.get("enabled"))
        self.code, self.title = saved.get("code"), saved.get("title")
        self.last_check = when(saved.get("last_check"))
        self.last_new_pull = when(saved.get("last_new_pull"))
        self.last_sync, self.pulls, self.last_error = when(saved.get("last_sync")), saved.get("pulls"), saved.get("last_error")
        self._found_at = saved.get("found_at") or 0.0
        self._next_check = saved.get("next_check") or 0.0
        self._retry_at = list(saved.get("retry_at") or [])
        self._ended_at = saved.get("ended_at")

    def _take_over(self) -> None:
        """Hosted: the state the last server left, where there is one."""
        if not store.hosted():
            return
        saved = store.get_setting(_STATE_KEY.format(self.guild))
        if isinstance(saved, dict):
            self._restore(saved)

    def _keep(self) -> None:
        """Hosted: leave the state where the next server finds it."""
        if store.hosted():
            store.put_setting(_STATE_KEY.format(self.guild), self._saved())

    def hosted_step(self) -> Optional[str]:
        """Hosted: this guild's step, for whoever's turn it is (the minute trigger, a page's poll): take over
        the state the last server left, update if one is due, and leave the state for the next. Returns the
        live log's code when it queued an update."""
        self._take_over()
        if not self.enabled:
            return None
        code = None
        try:
            if self.due():
                code = self.check()
        except Exception as exc:
            logger.exception("Live check for %s failed", self.guild)
            self.last_error = str(exc)
        self._keep()
        return code

    def pull_ended(self, end: dict, now: Optional[float] = None) -> None:
        """A Heroic or Mythic raid pull ended in the combat log: look for it on WCL right after."""
        self._take_over()   # hosted: another server may have moved things on since this one looked
        now = now or time.time()
        logger.info("Live (%s): %s %s in the combat log", self.guild, end["name"], "kill" if end["kill"] else "wipe")
        self._ended_at = now
        self._retry_at = [now + s for s in RETRY_AFTER_S]
        self._keep()

    def due(self, now: Optional[float] = None) -> bool:
        """Time for an update: the every-20-seconds one, or a retry after a pull ended."""
        now = now or time.time()
        retries = [t for t in self._retry_at if t <= now]
        if now < self._next_check and not retries:
            return False
        self._retry_at = [t for t in self._retry_at if t > now]
        self._next_check = now + CHECK_EVERY_S
        return True

    def note_new_pulls(self, n: int, total: Optional[int] = None) -> None:
        """Called when a live update finished: n new pulls, total Mythic pulls in the log now."""
        self.last_sync, self.pulls = datetime.now(), total
        if n:
            self.last_new_pull = datetime.now()
            if self._ended_at:   # how long the pull took to show up after it ended
                logger.info("Live (%s): %d new pull(s) %.1f s after the pull ended", self.guild, n,
                            time.time() - self._ended_at)
            self._retry_at, self._ended_at = [], None

    def check(self, now: Optional[float] = None) -> Optional[str]:
        """Queue an import (first time) or update of the live log. Returns its code, if any."""
        now = now or time.time()
        if self.last_new_pull and (datetime.fromtimestamp(now) - self.last_new_pull).total_seconds() > IDLE_OFF_S:
            logger.info("Live mode (%s) off: no new pull for %d minutes", self.guild, IDLE_OFF_S // 60)
            self.enabled = False
            return None
        token = wcl_auth.get_user_token()
        if not token:
            self.last_error = "Not signed in to Warcraft Logs."
            return None
        if not self.code or now - self._found_at > FIND_LOG_EVERY_S:
            from app.services.guild_logs import guild_reports
            reports = guild_reports(token, self.guild)["reports"]   # newest first
            live = next((r for r in reports if now * 1000 - (r.get("endTime") or 0) < LIVE_WITHIN_MS), None)
            self._found_at = now
            if live:
                self.code, self.title = live["code"], live.get("title") or live["code"]
        self.last_check, self.last_error = datetime.fromtimestamp(now), None
        if not self.code:
            return None
        with session_for(self.guild) as db:
            imported = db.query(Report.id).filter(Report.wcl_code == self.code).first() is not None
        import_queue.enqueue(self.code, self.title, update=imported, live=True, guild=self.guild)
        return self.code

    def status(self, tail: Optional[CombatLogTail] = None) -> dict:
        return {
            "guild": self.guild,
            "enabled": self.enabled,
            "code": self.code,
            "title": self.title,
            "last_check": _shown(self.last_check),
            "last_new_pull": _shown(self.last_new_pull),
            "last_sync": _shown(self.last_sync),
            "pulls": self.pulls,
            "last_error": self.last_error,
            "combat_log": tail.path.name if tail and tail.path else None,
        }


class LiveImports:
    """Every guild's live mode, run by one thread that also reads WoW's combat log."""

    def __init__(self):
        self._importers: dict[str, LiveImporter] = {}
        self._lock = threading.Lock()
        self._tail: Optional[CombatLogTail] = None
        self._wake = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._live_seen: set[str] = set()     # hosted: the live guilds as last read from the storage
        self._live_seen_at = 0.0

    def get(self, guild_id: str) -> LiveImporter:
        with self._lock:
            if guild_id not in self._importers:
                self._importers[guild_id] = LiveImporter(guild_id)
            return self._importers[guild_id]

    def live(self) -> list[LiveImporter]:
        with self._lock:
            return [i for i in self._importers.values() if i.enabled]

    def set_enabled(self, guild_id: str, on: bool) -> None:
        imp = self.get(guild_id)
        imp.set_enabled(on)
        if store.hosted():
            return      # no thread there: the minute trigger or a page's poll moves it on (check_due)
        if on:
            if self._tail is None:
                self._tail = CombatLogTail(settings.wow_logs_dir)   # starts at the log's current end
            if not self._thread:
                self._thread = threading.Thread(target=self._run, name="live-import", daemon=True)
                self._thread.start()
            self._wake.set()
        elif not self.live():
            self._tail = None   # the next switch-on starts at the log's end again

    def live_ids(self) -> set[str]:
        """The guilds in live mode: from memory (the desktop app's thread keeps it), or, hosted, from the
        storage, where the last server left the switches (looked at again every few seconds)."""
        if not store.hosted():
            with self._lock:
                return {i.guild for i in self._importers.values() if i.enabled}
        if time.time() - self._live_seen_at < 5.0:
            return set(self._live_seen)
        live = set()
        for g in guilds.all_guilds():
            saved = store.get_setting(_STATE_KEY.format(g.id))
            if isinstance(saved, dict) and saved.get("enabled"):
                live.add(g.id)
        self._live_seen, self._live_seen_at = live, time.time()
        return set(live)

    def check_due(self) -> list[str]:
        """Hosted: every guild's live step (LiveImporter.hosted_step). Returns the guilds whose live log it
        queued an update for."""
        if not store.hosted():
            return []
        return [g.id for g in guilds.all_guilds() if self.get(g.id).hosted_step()]

    def pull_ended(self, end: dict) -> list[str]:
        """A raid pull just ended in someone's combat log: every guild in live mode looks for it on Warcraft
        Logs right away. Returns them."""
        guild_ids = sorted(self.live_ids())
        for guild_id in guild_ids:
            self.get(guild_id).pull_ended(end)
        return guild_ids

    def forget(self, guild_id: str) -> None:
        """A deleted guild."""
        with self._lock:
            imp = self._importers.pop(guild_id, None)
        if imp:
            imp.enabled = False
        if store.hosted():
            store.delete_setting(_STATE_KEY.format(guild_id))
            self._live_seen_at = 0.0

    def _run(self) -> None:
        while True:
            self._wake.clear()
            live = self.live()
            tail = self._tail
            ends = []
            if live and tail:
                try:
                    ends = tail.poll()
                except Exception:   # never let the loop die
                    logger.exception("Combat log read failed")
            for imp in live:
                try:
                    for end in ends:
                        imp.pull_ended(end)
                    if imp.due():
                        imp.check()
                except Exception as exc:
                    logger.exception("Live check for %s failed", imp.guild)
                    imp.last_error = str(exc)
            if not self.live():
                self._tail = None
            self._wake.wait(WATCH_EVERY_S if self._tail and self._tail.folder else CHECK_EVERY_S)

    def status(self, guild_id: str) -> dict:
        imp = self.get(guild_id)
        if store.hosted():      # what the last server left, not only what this one remembers
            saved = store.get_setting(_STATE_KEY.format(guild_id))
            if isinstance(saved, dict):
                imp._restore(saved)
        out = imp.status(self._tail)
        names = guilds.labels()
        out["others_live"] = [names.get(g, g) for g in sorted(self.live_ids()) if g != guild_id]
        return out


live_imports = LiveImports()
