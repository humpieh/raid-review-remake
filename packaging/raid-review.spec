# PyInstaller build of the desktop app: dist\RaidReview\Raid Review.exe plus its _internal folder.
# Run through scripts\build-portable.ps1, which also makes the icon and the zip.
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

root = Path(SPECPATH).parent

# The app finds these next to its code (app/config.py: APP_DIR / PROJECT_DIR), as in a source checkout.
datas = [
    (str(root / "app" / "templates"), "app/templates"),
    (str(root / "app" / "static"), "app/static"),
    # The Angular app, built: the desktop app is this app (served from /live/ as on the hosted site, app/main.py),
    # looked for where a source checkout has it. scripts\build-portable.ps1 builds it first.
    (str(root / "web" / "dist" / "raid-review-web" / "browser"), "web/dist/raid-review-web/browser"),
    (str(root / "alembic.ini"), "."),
    (str(root / "migrations" / "env.py"), "migrations"),
    (str(root / "migrations" / "script.py.mako"), "migrations"),
]
datas += [(str(p), "migrations/versions") for p in sorted((root / "migrations" / "versions").glob("*.py"))]

a = Analysis(
    [str(root / "packaging" / "raid_review.py")],
    pathex=[str(root)],
    datas=datas,
    # uvicorn loads its protocol modules by name (the app itself: see raid_review.py).
    hiddenimports=collect_submodules("uvicorn") + ["sqlalchemy.dialects.sqlite"],
    excludes=["pytest", "tkinter"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Raid Review",
    icon=str(root / "app" / "static" / "app.ico"),
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="RaidReview", upx=False)
