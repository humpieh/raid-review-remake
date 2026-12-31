
from app import guilds


def front_path() -> str:
    """The application's front page. The pages are the Angular app (web/, served at /live/ by app/main.py) on the
    hosted site and in the desktop window alike (owner, 2026-12-31: the desktop app shows what the website shows)."""
    return "/live/"


def home_path() -> str:
    """Where "back to the application" leads: the welcome page while no guild is tracked (where main.py's
    needs_a_guild sends every other page too), the front page otherwise."""
    return front_path() if guilds.all_guilds() else "/welcome"


def safe_next(url: str) -> str:
    """A page of this site to go on to after a sign-in (the officer's, or Warcraft Logs'); anything else is home."""
    return url if url.startswith("/") and not url.startswith("//") and not url.startswith("/auth/") else home_path()
