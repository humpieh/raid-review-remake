"""Shared Jinja2 templates instance + filters used by every page."""
from fastapi.templating import Jinja2Templates

from app.config import APP_DIR

templates = Jinja2Templates(directory=APP_DIR / "templates")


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
templates.env.globals["asset"] = asset
templates.env.globals["zip"] = zip
