import os
from pathlib import Path

from pydantic_settings import BaseSettings

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent

# Per-user data folder (database lives here, outside the repo).
DATA_DIR = Path(os.environ.get("RAIDREVIEW_DATA_DIR") or Path(os.environ["LOCALAPPDATA"]) / "RaidReviewLocal")
DATA_DIR.mkdir(parents=True, exist_ok=True)


class Settings(BaseSettings):
    database_url: str = f"sqlite:///{(DATA_DIR / 'raidreview.db').as_posix()}"
    wcl_client_id: str = ""
    wcl_client_secret: str = ""
    # Logs dropdown only shows this guild's reports (empty = all your guilds + personal logs).
    wcl_guild: str = "MyGuild"
    # Fixed so the WCL sign-in redirect URL (http://127.0.0.1:<port>/auth/wcl/callback) stays stable.
    port: int = 47820
    # WoW's combat log folder: live mode looks for a pull on WCL as soon as it ends there (empty = off).
    wow_logs_dir: str = r"D:\Program Files\World of Warcraft\_retail_\Logs"

    # Repo .env first, then one in the data folder (later file wins).
    model_config = {"env_file": (PROJECT_DIR / ".env", DATA_DIR / ".env"), "extra": "ignore"}


settings = Settings()
