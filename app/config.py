import os
import sys
from pathlib import Path

from pydantic_settings import BaseSettings

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent

# Per-user data folder (database lives here, outside the repo). The portable app (a PyInstaller build) keeps its
# own folder, so it never shares data with a copy run from source on the same computer.
FROZEN = getattr(sys, "frozen", False)
DATA_DIR = Path(os.environ.get("RAIDREVIEW_DATA_DIR") or Path(os.environ.get("LOCALAPPDATA") or Path.home())
                / ("RaidReview" if FROZEN else "RaidReviewLocal"))
DATA_DIR.mkdir(parents=True, exist_ok=True)


class Settings(BaseSettings):
    # A hosted deployment keeps all of its state in a PostgreSQL database (app/store.py): the tracked guilds,
    # the sign-in, each guild's tables. Empty on the desktop app, whose state lives in its data folder.
    database_url: str = ""
    wcl_client_id: str = ""
    wcl_client_secret: str = ""
    # Fixed so the WCL sign-in redirect URL (http://127.0.0.1:<port>/auth/wcl/callback) stays stable.
    port: int = 47820
    # WoW's combat log folder: live mode looks for a pull on WCL as soon as it ends there (empty = off).
    wow_logs_dir: str = r"C:\Program Files (x86)\World of Warcraft\_retail_\Logs"

    # Repo .env first, then one in the data folder (later file wins).
    model_config = {"env_file": (PROJECT_DIR / ".env", DATA_DIR / ".env"), "extra": "ignore"}


settings = Settings()
