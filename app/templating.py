"""The Jinja2 templates of the pages the server renders itself, with the filters they use: the way in (the
welcome page, sign-in, setup and the password change; app/routers/guilds.py and auth.py) and the Improve result
(app/routers/improve.py, shown by the app in its raider page's Improve tab). Every other page is the Angular
app (web/).
"""
from fastapi.templating import Jinja2Templates

from app.config import APP_DIR

templates = Jinja2Templates(directory=APP_DIR / "templates")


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


def asset(path: str) -> str:
    """URL for a static file with its modification time appended, so the desktop
    window's persistent cache can never serve an outdated JS/CSS file."""
    try:
        version = int((APP_DIR / "static" / path).stat().st_mtime)
    except OSError:
        version = 0
    return f"/static/{path}?v={version}"


templates.env.filters["short_num"] = short_num
templates.env.globals["asset"] = asset


def _front_path() -> str:
    from app.dependencies import front_path
    return front_path()


def _home_path() -> str:
    from app.dependencies import home_path   # the welcome page while no guild is tracked, the front page otherwise
    return home_path()


templates.env.globals["front_path"] = _front_path
templates.env.globals["home_path"] = _home_path
