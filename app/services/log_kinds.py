"""What difficulties each of a guild's logs holds: the split behind the Ingest page's two import buttons, "Import
Mythic logs" and "Import Heroic logs" (owner, 2026-12-24). The page asks for the difficulties of the logs it shows
and does not know yet, each time it loads, with no cap; a log is read once, for 1 Warcraft Logs point (measured that
day: 0.15 s a log when a list's logs are read together), and remembered. A log with pulls of both kinds belongs to
both buttons: it is imported whole, and every pull is stored and counted under its own difficulty, so a Heroic fail
is never a Mythic fail (app/difficulty.py)."""
from typing import Optional

from app import store
from app.difficulty import HEROIC, MYTHIC

PREFIX = "log-kinds:"     # hosted: in the settings store, one entry a guild: {"<code>": {"mythic", "heroic", "lower"}}
KEEP = 500                # the newest logs remembered
MISSING = {"mythic": False, "heroic": False, "lower": False, "missing": True}   # Warcraft Logs would not show it
_memory: dict = {}        # desktop, where there is no settings store: kept while the app runs, as live mode's state is


def kind_of(fights: Optional[list]) -> dict:
    """A report's difficulties from its fights: whether it holds Mythic pulls, Heroic pulls, and pulls below Heroic
    (Normal, Raid Finder). A boss pull has a `kill` of true or false, as the ingestion tells them apart."""
    if fights is None:
        return dict(MISSING)
    diffs = {f.get("difficulty") for f in fights if f.get("kill") is not None}
    return {"mythic": MYTHIC in diffs, "heroic": HEROIC in diffs,
            "lower": any(d is not None and d not in (HEROIC, MYTHIC) for d in diffs)}


def load(guild: str) -> dict:
    if store.hosted():
        return dict(store.get_setting(PREFIX + guild) or {})
    return dict(_memory.get(guild, {}))


def record(guild: str, kinds: dict) -> None:
    """Remember each log's kind, by code; the newest KEEP stay."""
    known = load(guild)
    known.update(kinds)
    if len(known) > KEEP:
        known = dict(list(known.items())[-KEEP:])
    if store.hosted():
        store.put_setting(PREFIX + guild, known)
    else:
        _memory[guild] = known


def forget(guild: str) -> None:
    """Drop what is remembered of a guild (tests)."""
    if store.hosted():
        store.delete_setting(PREFIX + guild)
    else:
        _memory.pop(guild, None)
