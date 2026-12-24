"""A tracked guild's logs on Warcraft Logs: the list behind the Ingest page, auto-import and live mode; the guild a
pasted log belongs to; and a guild by the address of its page there (adding a guild)."""
import re
from typing import Optional

from app import guilds
from app.config import settings
from app.services import wcl_auth
from app.services.wcl import WCLClient

# The address of a guild's page on Warcraft Logs: https://www.warcraftlogs.com/guild/id/<n>
GUILD_URL_RE = re.compile(r"warcraftlogs\.com/guild/(?:[^/]+/)*?(?:id/)?(\d+)(?![\d])")


def is_guild_url(url: str) -> bool:
    return bool(GUILD_URL_RE.search(url))


def _client(token: Optional[str] = None) -> WCLClient:
    return WCLClient(settings.wcl_client_id, settings.wcl_client_secret,
                     user_token=token or wcl_auth.get_user_token())


def guild_reports(token: str, guild_id: str) -> dict:
    """The guild's newest logs. A guild without a WCL id gets it once from the signed-in user's guilds (by name)."""
    wcl = _client(token)
    user = wcl.fetch_current_user()
    g = guilds.get(guild_id)
    if g.wcl_id is None:
        mine = next((x for x in user.get("guilds") or [] if x["name"].lower() == g.name.lower()), None)
        if not mine:
            return {"user": user["name"], "guild": None, "guild_missing": True, "reports": []}
        server = mine.get("server") or {}
        g = guilds.update(guild_id, wcl_id=mine["id"], server=g.server or server.get("name") or "",
                          region=g.region or ((server.get("region") or {}).get("slug") or "").lower())
    reports = wcl.fetch_reports(guild_id=g.wcl_id)
    return {"user": user["name"], "guild": guilds.label(guild_id), "guild_missing": False,
            "reports": sorted(reports, key=lambda r: r["startTime"], reverse=True)}


def client_for(token: Optional[str] = None) -> WCLClient:
    """The site's client for a Warcraft Logs request made outside the ingestion (the difficulty check)."""
    return _client(token)


def report_guild(code: str) -> dict:
    """{"title", "zone": {"id", "name"}, "guild": {...} or None} for a log."""
    return _client().fetch_report_guild(code)


def guild_from_url(url: str) -> dict:
    """{"guild": {"id", "name", "server": {...}}} for the address of a guild's page on Warcraft Logs
    (…/guild/id/<n>); {"guild": None} if Warcraft Logs has no guild with that id."""
    match = GUILD_URL_RE.search(url)
    return {"guild": _client().fetch_guild(int(match.group(1)))}
