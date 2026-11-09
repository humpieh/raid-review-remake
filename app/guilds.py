"""Tracked guilds (owner, 2026-11-09): every guild has its own SQLite database, and the sidebar's guild dropdown
picks which one the whole app shows. MyGuild (the default guild) keeps the original raidreview.db in the data
folder; any other guild lives in guilds/<id>/raidreview.db. The WCL cache, the sign-in, game data, boss
mechanics and data rules are shared.

The list and the selection are kept in guilds.json in the data folder. A process can pin a guild with the
RR_GUILD environment variable (dev scripts: --guild <id>, see app/guild_cli.py).
"""
import json
import os
import re
import threading
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

from app.config import DATA_DIR, settings

REGISTRY = DATA_DIR / "guilds.json"
DEFAULT_ID = "myguild"
_lock = threading.RLock()


@dataclass
class Guild:
    id: str
    name: str
    server: str = ""          # e.g. "Ravencrest"
    server_slug: str = ""
    region: str = ""          # e.g. "eu"
    wcl_id: Optional[int] = None
    label: str = ""           # set by the owner; empty = the name
    auto_import: bool = False
    zone_id: Optional[int] = None   # the raid the guild was added for (its current-tier import)

    @property
    def is_default(self) -> bool:
        return self.id == DEFAULT_ID

    @property
    def folder(self) -> Path:
        return DATA_DIR / "guilds" / self.id

    @property
    def db_url(self) -> str:
        if self.is_default:
            return settings.database_url
        return f"sqlite:///{(self.folder / 'raidreview.db').as_posix()}"

    @property
    def db_path(self) -> Optional[Path]:
        """The SQLite file (None for an in-memory database, as in tests)."""
        url = self.db_url
        if not url.startswith("sqlite:///") or url.endswith(":memory:"):
            return None
        return Path(url[len("sqlite:///"):])


def _default() -> Guild:
    # The old single-guild setting: auto-import's on/off switch lived in settings.json.
    auto = False
    try:
        auto = bool(json.loads((DATA_DIR / "settings.json").read_text()).get("auto_import"))
    except (OSError, ValueError):
        pass
    return Guild(id=DEFAULT_ID, name=settings.wcl_guild or "MyGuild", auto_import=auto)


def _load() -> dict:
    try:
        data = json.loads(REGISTRY.read_text(encoding="utf-8"))
        guilds = [Guild(**g) for g in data.get("guilds", [])]
    except (OSError, ValueError, TypeError):
        data, guilds = {}, []
    if not any(g.is_default for g in guilds):
        guilds.insert(0, _default())
    return {"selected": data.get("selected") or DEFAULT_ID, "guilds": guilds}


def _save(data: dict) -> None:
    out = {"selected": data["selected"], "guilds": [asdict(g) for g in data["guilds"]]}
    tmp = REGISTRY.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(REGISTRY)


def all_guilds() -> list[Guild]:
    with _lock:
        return _load()["guilds"]


def get(guild_id: str) -> Optional[Guild]:
    return next((g for g in all_guilds() if g.id == guild_id), None)


def current_id() -> str:
    """The guild this process shows: RR_GUILD (dev scripts) or the dropdown's choice."""
    with _lock:
        data = _load()
    ids = {g.id for g in data["guilds"]}
    pinned = os.environ.get("RR_GUILD")
    if pinned in ids:
        return pinned
    return data["selected"] if data["selected"] in ids else DEFAULT_ID


def selected_id() -> str:
    """The dropdown's choice (what the running app shows), whatever RR_GUILD says."""
    with _lock:
        data = _load()
    return data["selected"] if any(g.id == data["selected"] for g in data["guilds"]) else DEFAULT_ID


def current() -> Guild:
    return get(current_id()) or _default()


def select(guild_id: str) -> None:
    with _lock:
        data = _load()
        if not any(g.id == guild_id for g in data["guilds"]):
            raise ValueError(f"Unknown guild {guild_id}")
        data["selected"] = guild_id
        _save(data)


def update(guild_id: str, **fields) -> Guild:
    with _lock:
        data = _load()
        g = next(g for g in data["guilds"] if g.id == guild_id)
        for k, v in fields.items():
            setattr(g, k, v)
        _save(data)
        return g


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "guild"


def find(wcl_id: Optional[int] = None, name: str = "", server_slug: str = "", region: str = "") -> Optional[Guild]:
    for g in all_guilds():
        if wcl_id and g.wcl_id == wcl_id:
            return g
        if (name and g.name.lower() == name.lower() and server_slug and g.server_slug == server_slug
                and g.region == region):
            return g
    return None


def add(name: str, server: str = "", server_slug: str = "", region: str = "", wcl_id: Optional[int] = None,
        zone_id: Optional[int] = None) -> Guild:
    with _lock:
        data = _load()
        ids = {g.id for g in data["guilds"]}
        base = _slug(name)
        gid = base if base not in ids else f"{base}-{_slug(server_slug or server)}"
        n = 2
        while gid in ids:
            gid, n = f"{base}-{n}", n + 1
        g = Guild(id=gid, name=name, server=server, server_slug=server_slug, region=region, wcl_id=wcl_id,
                  zone_id=zone_id)
        data["guilds"].append(g)
        _save(data)
        return g


def remove(guild_id: str) -> None:
    if guild_id == DEFAULT_ID:
        raise ValueError("MyGuild can't be deleted.")
    with _lock:
        data = _load()
        data["guilds"] = [g for g in data["guilds"] if g.id != guild_id]
        if data["selected"] == guild_id:
            data["selected"] = DEFAULT_ID
        _save(data)


def labels() -> dict[str, str]:
    """What the dropdown shows: the label, or the name, with the server added when two guilds share a name."""
    gs = all_guilds()
    names = [g.name.lower() for g in gs]
    out = {}
    for g in gs:
        if g.label:
            out[g.id] = g.label
        elif names.count(g.name.lower()) > 1 and g.server:
            out[g.id] = f"{g.name} ({g.server})"
        else:
            out[g.id] = g.name
    return out


def label(guild_id: str) -> str:
    return labels().get(guild_id, guild_id)
