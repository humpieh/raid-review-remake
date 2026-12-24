from fastapi import Request

from app import guilds, store


def flash(request: Request, message: str, category: str = "info") -> None:
    msgs = request.session.setdefault("flash_messages", [])
    msgs.append({"message": message, "category": category})


def pop_flash(request: Request) -> list[dict]:
    return request.session.pop("flash_messages", [])


def front_path() -> str:
    """The application's front page: the Angular app on the hosted site, where it is the default interface
    (owner, 2026-12-24), and the server-rendered dashboard in the desktop app."""
    return "/live/" if store.hosted() else "/dashboard"


def home_path() -> str:
    """Where "back to the application" leads: the welcome page while no guild is tracked (where main.py's
    needs_a_guild sends every other page too), the front page otherwise."""
    return front_path() if guilds.all_guilds() else "/welcome"


def safe_next(url: str) -> str:
    """A page of this site to go on to after a sign-in (the officer's, or Warcraft Logs'); anything else is home."""
    return url if url.startswith("/") and not url.startswith("//") and not url.startswith("/auth/") else home_path()
