"""Sign in with Warcraft Logs (OAuth2 authorization-code flow).

The user logs in on warcraftlogs.com inside the app window; we only ever see the
resulting token, which lets the user API (/api/v2/user) see the same reports the
user can see on the site — including unlisted and private guild logs.

The token is stored in the per-user data folder, never in the repo.
"""
import json
import logging
import secrets
from datetime import datetime, timedelta
from typing import Optional
from urllib.parse import urlencode

import httpx

from app.config import DATA_DIR, settings

logger = logging.getLogger(__name__)

AUTHORIZE_URL = "https://www.warcraftlogs.com/oauth/authorize"
TOKEN_URL = "https://www.warcraftlogs.com/oauth/token"
TOKEN_FILE = DATA_DIR / "wcl_user_token.json"

# True between "Sign in" and the callback. The desktop window uses it to steer back
# to the approval page when WCL's login drops the user on its homepage instead.
signin_pending = False


def new_state() -> str:
    return secrets.token_urlsafe(24)


def authorize_url(redirect_uri: str, state: str) -> str:
    return AUTHORIZE_URL + "?" + urlencode({
        "client_id": settings.wcl_client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "state": state,
    })


def _save(token: dict) -> None:
    expires_in = token.get("expires_in")
    TOKEN_FILE.write_text(json.dumps({
        "access_token": token["access_token"],
        "refresh_token": token.get("refresh_token"),
        "expires_at": (datetime.utcnow() + timedelta(seconds=expires_in - 60)).isoformat() if expires_in else None,
    }))


def _request_token(data: dict) -> dict:
    resp = httpx.post(TOKEN_URL, data=data, auth=(settings.wcl_client_id, settings.wcl_client_secret), timeout=30)
    resp.raise_for_status()
    return resp.json()


def exchange_code(code: str, redirect_uri: str) -> None:
    _save(_request_token({"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri}))


def get_user_token() -> Optional[str]:
    """Current user access token, refreshed if expired. None when not signed in."""
    if not TOKEN_FILE.exists():
        return None
    try:
        tok = json.loads(TOKEN_FILE.read_text())
    except (OSError, ValueError):
        return None
    expires_at = tok.get("expires_at")
    if not expires_at or datetime.utcnow() < datetime.fromisoformat(expires_at):
        return tok["access_token"]
    if not tok.get("refresh_token"):
        sign_out()
        return None
    try:
        _save(_request_token({"grant_type": "refresh_token", "refresh_token": tok["refresh_token"]}))
    except httpx.HTTPError:
        logger.warning("WCL token refresh failed; signing out", exc_info=True)
        sign_out()
        return None
    return json.loads(TOKEN_FILE.read_text())["access_token"]


def sign_out() -> None:
    TOKEN_FILE.unlink(missing_ok=True)
