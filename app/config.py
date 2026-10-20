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

    # Repo .env first, then one in the data folder (later file wins).
    model_config = {"env_file": (PROJECT_DIR / ".env", DATA_DIR / ".env"), "extra": "ignore"}


settings = Settings()
