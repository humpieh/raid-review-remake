"""Talent and item-bonus names (Raidbots' public static data — owner's choice, 2026-10-24).

Warcraft Logs gives talents only as entry ids (e.g. 112509) and gear bonuses as numbers; these files
name them: talents.json (every spec's class/spec/hero tree: entry id -> name, spell id, hero tree)
and bonuses.json (bonus id -> the special effect it adds, e.g. an embellishment). Downloaded once to
the data folder and again only when a log has a talent id the saved file doesn't know (a new patch),
at most once a day.
"""
import json
import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import httpx

from app import store
from app.config import DATA_DIR

logger = logging.getLogger(__name__)

BASE_URL = "https://www.raidbots.com/static/data/live/"
FOLDER = DATA_DIR / "game_data"
REFRESH_AFTER_S = 24 * 3600
_lock = threading.Lock()
_cache: dict[str, object] = {}


def _saved(name: str):
    """The saved file's text and its age in seconds, or None when there is none."""
    if store.hosted():
        return store.read_file(name)
    path: Path = FOLDER / name
    if not path.exists():
        return None
    return path.read_text(encoding="utf-8"), time.time() - path.stat().st_mtime


def _save(name: str, text: str) -> None:
    if store.hosted():
        store.write_file(name, text)
    else:
        FOLDER.mkdir(parents=True, exist_ok=True)
        (FOLDER / name).write_text(text, encoding="utf-8")


def _load(name: str, force: bool = False):
    """The parsed file, downloading it if missing (or `force` and the saved one is a day old)."""
    with _lock:
        saved = _saved(name)
        if saved is None or (force and saved[1] > REFRESH_AFTER_S):
            resp = httpx.get(BASE_URL + name, timeout=60, follow_redirects=True)
            resp.raise_for_status()
            json.loads(resp.text)            # only save valid JSON
            _save(name, resp.text)
            _cache.pop(name, None)
            logger.info("Downloaded %s (%d KB)", name, len(resp.text) // 1024)
            saved = (resp.text, 0)
        if name not in _cache:
            _cache[name] = json.loads(saved[0])
        return _cache[name]


@dataclass(frozen=True)
class Talent:
    entry_id: int
    name: str
    spell_id: Optional[int]
    node_id: int
    tree: str                     # "class" | "spec" | "hero" | "subtree" (the hero tree choice itself)
    hero_tree: Optional[str]      # hero talents and subtree choices: the hero tree's name


def talents_for(class_name: str, spec: str, needed_ids=()) -> dict[int, Talent]:
    """{entry id: Talent} for one spec ("Death Knight", "Frost"). If an id in `needed_ids` is unknown
    (a newer patch than the saved file), the file is downloaded again (at most once a day)."""
    def index(data):
        tree = next((t for t in data if t.get("className") == class_name and t.get("specName") == spec), None)
        if not tree:
            return {}
        sub_names = {e.get("traitSubTreeId"): e["name"] for n in tree.get("subTreeNodes", []) for e in n.get("entries", [])}
        out = {}
        for kind, key in (("class", "classNodes"), ("spec", "specNodes"), ("hero", "heroNodes"), ("subtree", "subTreeNodes")):
            for n in tree.get(key, []):
                for e in n.get("entries", []):
                    if "id" not in e:
                        continue
                    hero = e["name"] if kind == "subtree" else sub_names.get(n.get("subTreeId")) if kind == "hero" else None
                    out[e["id"]] = Talent(e["id"], e.get("name") or f"Talent {e['id']}", e.get("spellId"), n["id"], kind, hero)
        return out
    got = index(_load("talents.json"))
    if any(i not in got for i in needed_ids):
        try:
            got = index(_load("talents.json", force=True))
        except httpx.HTTPError as exc:
            logger.warning("Talent data refresh failed: %s", exc)
    return got


def gear_effects(bonus_ids) -> list[str]:
    """Names of the special effects these bonus ids add to an item (embellishments, raid-item effects)."""
    bonuses = _load("bonuses.json")
    names = []
    for b in bonus_ids or ():
        effect = (bonuses.get(str(b)) or {}).get("effect") or {}
        name = (effect.get("spell") or {}).get("name")
        if name:
            names.append(name)
    return names
