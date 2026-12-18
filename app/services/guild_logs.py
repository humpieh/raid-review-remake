"""A tracked guild's logs on Warcraft Logs: the list behind the Ingest dropdown, auto-import and live mode, and
the guild a pasted log belongs to (adding a guild)."""
from typing import Optional

from app import guilds
from app.config import settings
from app.services import wcl_auth
from app.services.wcl import WCLClient

TIER_IMPORT_LIMIT = 100   # WCL's page maximum: a guild's logs in one raid (adding a guild)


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


def report_guild(code: str) -> dict:
    """{"title", "zone": {"id", "name"}, "guild": {...} or None} for a log."""
    return _client().fetch_report_guild(code)


def tier_reports(wcl_id: int, zone_id: int) -> list[dict]:
    """The guild's logs in one raid, oldest first."""
    reports = _client().fetch_reports(guild_id=wcl_id, zone_id=zone_id, limit=TIER_IMPORT_LIMIT)
    return sorted(reports, key=lambda r: r["startTime"])
