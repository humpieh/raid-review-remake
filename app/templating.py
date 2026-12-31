"""The Jinja2 templates of the pages the server renders itself, with the globals they use: the way in (the
welcome page, sign-in, setup and the password change; app/routers/guilds.py and auth.py). Every other page
is the Angular app (web/), which builds the Improve tab from JSON too (app/routers/improve.py).
"""
from fastapi.templating import Jinja2Templates

from app.config import APP_DIR

templates = Jinja2Templates(directory=APP_DIR / "templates")


def asset(path: str) -> str:
    """URL for a static file with its modification time appended, so the desktop
    window's persistent cache can never serve an outdated JS/CSS file."""
    try:
        version = int((APP_DIR / "static" / path).stat().st_mtime)
    except OSError:
        version = 0
    return f"/static/{path}?v={version}"


templates.env.globals["asset"] = asset


def _front_path() -> str:
    from app.dependencies import front_path
    return front_path()


def _home_path() -> str:
    from app.dependencies import home_path   # the welcome page while no guild is tracked, the front page otherwise
    return home_path()


templates.env.globals["front_path"] = _front_path
templates.env.globals["home_path"] = _home_path
