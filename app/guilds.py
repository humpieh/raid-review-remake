"""Tracked guilds: every guild has its own SQLite database (guilds/<id>/raidreview.db in the data folder), and the
sidebar's guild dropdown picks which one the whole app shows. A fresh install tracks no guild: the welcome page
asks for one of the guild's logs. The WCL cache, the sign-in, game data, boss mechanics and data rules are shared.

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

from app.config import DATA_DIR

REGISTRY = DATA_DIR / "guilds.json"
VERSION = 2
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
    db_file: str = ""         # the database's path when it isn't in the guild's folder (an older install)

    @property
    def folder(self) -> Path:
        return DATA_DIR / "guilds" / self.id

    @property
    def db_url(self) -> str:
        if self.db_file:
            return self.db_file if self.db_file.startswith("sqlite:") else f"sqlite:///{Path(self.db_file).as_posix()}"
        return f"sqlite:///{(self.folder / 'raidreview.db').as_posix()}"

    @property
    def db_path(self) -> Optional[Path]:
        """The SQLite file (None for an in-memory database, as in tests)."""
        url = self.db_url
        if not url.startswith("sqlite:///") or url.endswith(":memory:"):
            return None
        return Path(url[len("sqlite:///"):])


def _upgrade(data: dict, guilds: list[Guild]) -> None:
    """Version 1 (single-guild installs grown into several): the first guild was the built-in one, and its
    database was raidreview.db in the data folder. It keeps that file."""
    root = DATA_DIR / "raidreview.db"
    if guilds and not guilds[0].db_file and root.exists():
        guilds[0].db_file = str(root)


def _load() -> dict:
    try:
        data = json.loads(REGISTRY.read_text(encoding="utf-8"))
        guilds = [Guild(**g) for g in data.get("guilds", [])]
    except (OSError, ValueError, TypeError):
        data, guilds = {}, []
    if data and data.get("version", 1) < VERSION:
        _upgrade(data, guilds)
        _save({"selected": data.get("selected"), "guilds": guilds})
    return {"selected": data.get("selected"), "guilds": guilds}


def _save(data: dict) -> None:
    out = {"version": VERSION, "selected": data["selected"], "guilds": [asdict(g) for g in data["guilds"]]}
    tmp = REGISTRY.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(REGISTRY)


def all_guilds() -> list[Guild]:
    with _lock:
        return _load()["guilds"]


def get(guild_id: str) -> Optional[Guild]:
    return next((g for g in all_guilds() if g.id == guild_id), None)


def _selected(data: dict) -> str:
    ids = [g.id for g in data["guilds"]]
    return data["selected"] if data["selected"] in ids else (ids[0] if ids else "")


def current_id() -> str:
    """The guild this process shows: RR_GUILD (dev scripts) or the dropdown's choice ("" = no guild tracked yet)."""
    with _lock:
        data = _load()
    pinned = os.environ.get("RR_GUILD")
    if pinned and any(g.id == pinned for g in data["guilds"]):
        return pinned
    return _selected(data)


def selected_id() -> str:
    """The dropdown's choice (what the running app shows), whatever RR_GUILD says."""
    with _lock:
        return _selected(_load())


def current() -> Optional[Guild]:
    return get(current_id())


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
    with _lock:
        data = _load()
        data["guilds"] = [g for g in data["guilds"] if g.id != guild_id]
        if data["selected"] == guild_id:
            data["selected"] = data["guilds"][0].id if data["guilds"] else None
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
