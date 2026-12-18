"""Entry point of the installed app (packaging/raid-review.spec builds "Raid Review.exe" from it)."""
import app.main  # noqa: F401  (uvicorn loads it by name, so PyInstaller must see the import)
from app.desktop import main

if __name__ == "__main__":
    main()
