"""Tracked guilds: every guild has its own database, and the sidebar's guild dropdown picks which one the app
shows. A fresh install tracks no guild: the welcome page asks for one of the guild's logs. The WCL cache, the
sign-in, game data, boss mechanics and data rules are shared.

Where all this is kept depends on the deployment.

Desktop app: guilds.json in the data folder, one SQLite database per guild (guilds/<id>/raidreview.db in the
data folder), and the dropdown's choice is kept there too, for the whole app. A process can pin a guild with
the RR_GUILD environment variable (dev scripts: --guild <id>, see app/guild_cli.py).

Hosted (app/store.py): the tracked guilds are rows of the hosted database, each guild's tables are a schema of
its own (app/database.py), and the dropdown's choice belongs to each visitor's session only (app/main.py puts
it into this request's context): one visitor switching guilds must not change what the others see.
"""
import json
import os
import re
import threading
import time
from contextvars import ContextVar, Token
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Optional

from app import store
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


# Hosted: the guild this request is about (the visitor's choice), set for the length of the request.
_request_guild: ContextVar[Optional[str]] = ContextVar("raidreview_guild", default=None)


def use_guild(guild_id: Optional[str]) -> Token:
    """Hosted: make this guild the current one until forget_guild. Returns the token forget_guild needs."""
    return _request_guild.set(guild_id)


def forget_guild(token: Token) -> None:
    _request_guild.reset(token)


def _upgrade(data: dict, guilds: list[Guild]) -> None:
    """Version 1 (single-guild installs grown into several): the first guild was the built-in one, and its
    database was raidreview.db in the data folder. It keeps that file."""
    root = DATA_DIR / "raidreview.db"
    if guilds and not guilds[0].db_file and root.exists():
        guilds[0].db_file = str(root)


# Hosted: the registry as last read from the database. It is asked for on every request (the middleware in
# main.py, the sidebar, every session), so it is kept for a few seconds; whoever writes it through this
# module drops it at once, and another server sees the change after that.
_CACHE_S = 5.0
_cached: list[Guild] = []
_cached_at = 0.0


def _load() -> dict:
    global _cached, _cached_at
    if store.hosted():
        now = time.monotonic()
        if now - _cached_at >= _CACHE_S:
            _cached = [Guild(**row) for row in store.list_guilds()]
            _cached_at = now
        # Copies: update() changes a Guild before saving it.
        return {"selected": None, "guilds": [replace(g) for g in _cached]}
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
    global _cached_at
    if store.hosted():
        keep = {g.id for g in data["guilds"]}
        for row in store.list_guilds():
            if row["id"] not in keep:
                store.delete_guild(row["id"])
        for g in data["guilds"]:
            store.put_guild(asdict(g))
        _cached_at = 0.0
        return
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
    """The guild this request shows. RR_GUILD pins one (dev scripts). On a hosted deployment it is the visitor's
    choice for this request, else the first guild; on the desktop app the dropdown's stored choice."""
    with _lock:
        data = _load()
    pinned = os.environ.get("RR_GUILD")
    if pinned and any(g.id == pinned for g in data["guilds"]):
        return pinned
    if store.hosted():
        ids = [g.id for g in data["guilds"]]
        chosen = _request_guild.get()
        return chosen if chosen in ids else (ids[0] if ids else "")
    return _selected(data)


def selected_id() -> str:
    """The dropdown's choice for the current request (hosted: this visitor's; desktop: the stored one)."""
    if store.hosted():
        return _request_guild.get() or ""
    with _lock:
        return _selected(_load())


def current() -> Optional[Guild]:
    return get(current_id())


def select(guild_id: str, session=None) -> None:
    """Show this guild from now on. The desktop app: for the whole app (guilds.json). A hosted deployment: for
    this visitor only, in their session, and for the rest of this request."""
    with _lock:
        if not any(g.id == guild_id for g in _load()["guilds"]):
            raise ValueError(f"Unknown guild {guild_id}")
        if store.hosted():
            if session is not None:
                session["guild"] = guild_id
            _request_guild.set(guild_id)
            return
        data = _load()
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
                and region and g.region == region):
            return g
    return None


def add(name: str, server: str = "", server_slug: str = "", region: str = "", wcl_id: Optional[int] = None,
        zone_id: Optional[int] = None) -> Guild:
    """A guild's id is a slug of its name (and server, when two share a name): it names its database, and on a
    hosted deployment its schema (app/store.py)."""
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
