"""Shared Jinja2 templates instance + filters used by every page."""
from datetime import timezone
from zoneinfo import ZoneInfo

from fastapi.templating import Jinja2Templates

from app.config import APP_DIR
from app.death_limit import DEATH_LIMITS, DEFAULT_DEATH_LIMIT, death_limit

_EUROPE = ZoneInfo("Europe/Stockholm")


def stockholm_time(dt) -> str:
    """A stored instant as the clock in Stockholm shows it: 24-hour, YYYY-MM-DD HH:MM. None -> 'never'."""
    if dt is None:
        return "never"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(_EUROPE).strftime("%Y-%m-%d %H:%M")


def _wipe_limit(request) -> dict:
    """The filter bar's "Wipe at" dropdown (filter_bar) and the page texts that name the limit:
    death_nth = "2nd", first_deaths = "first 2 deaths" / "first death"."""
    n = death_limit(request)
    return {"death_limit": n, "death_limits": DEATH_LIMITS, "default_death_limit": DEFAULT_DEATH_LIMIT,
            "death_nth": f"{n}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(n, 'th')}",
            "first_deaths": "first death" if n == 1 else f"first {n} deaths"}


templates = Jinja2Templates(directory=APP_DIR / "templates", context_processors=[_wipe_limit])


def class_slug(class_name) -> str:
    """'Death Knight' -> 'death-knight' — pairs with the .cls-* colours in theme.css."""
    return (class_name or "unknown").strip().lower().replace(" ", "-")


def short_num(n) -> str:
    """1234567 -> '1.2M', 45300 -> '45K', 1500 -> '1.5K'."""
    if n is None:
        return "—"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 10_000:
        return f"{n / 1_000:.0f}K"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(int(n))


def parse_tier(p) -> str:
    """Warcraft Logs' colour band for a parse %: 100 gold, 99 pink, 95 orange, 75 purple, 50 blue, 25 green."""
    if p is None:
        return "grey"
    for floor, name in ((100, "gold"), (99, "pink"), (95, "orange"), (75, "purple"), (50, "blue"), (25, "green")):
        if p >= floor:
            return name
    return "grey"


def asset(path: str) -> str:
    """URL for a static file with its modification time appended, so the desktop
    window's persistent cache can never serve an outdated JS/CSS file."""
    try:
        version = int((APP_DIR / "static" / path).stat().st_mtime)
    except OSError:
        version = 0
    return f"/static/{path}?v={version}"


templates.env.filters["class_slug"] = class_slug
templates.env.filters["short_num"] = short_num
templates.env.filters["parse_tier"] = parse_tier
templates.env.filters["stockholm_time"] = stockholm_time
templates.env.globals["asset"] = asset
templates.env.globals["zip"] = zip


def _guild_nav() -> dict:
    from app.routers.guilds import guild_nav   # lazy: the router imports this module's templates
    return guild_nav()


templates.env.globals["guild_nav"] = _guild_nav


def _difficulty_nav(request) -> dict:
    """The sidebar's difficulty switch (app/difficulty.py), its pulls counted with the page's own session
    (get_db leaves it on the request) when there is one."""
    from app.difficulty import nav   # lazy: it may open a session through app/database.py
    return nav(getattr(request.state, "db", None))


templates.env.globals["difficulty_nav"] = _difficulty_nav


def _update_available():
    from app.services.updates import available
    return available()


templates.env.globals["update_available"] = _update_available


def _signed_in_officer(request):
    """The officer signed in for this request (app/main.py's needs_officer), or None (desktop, or signed out)."""
    return getattr(request.state, "officer", None)


templates.env.globals["signed_in_officer"] = _signed_in_officer


def _front_path() -> str:
    from app.dependencies import front_path   # it asks the storage which kind of site this is
    return front_path()


templates.env.globals["front_path"] = _front_path


def _home_path() -> str:
    from app.dependencies import home_path   # the same, and whether a guild is tracked
    return home_path()


templates.env.globals["home_path"] = _home_path
