import secrets
from contextlib import asynccontextmanager

from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app.config import APP_DIR, PROJECT_DIR, settings
from app.database import SessionLocal
from app.models import TrackedAbility
from app.routers import bosses, dashboard, guild_check, improve, mechanics, raiders, tools, wcl
from app.services.auto_import import auto_importer
from app.services.improve import interrupted_improve_analyses
from app.services.raider_names import merge_renamed

# Ability IDs sourced from the guild's tracker spec.
# category: defensive_cd — personal defensive cooldowns
# category: hp_pot       — healthstones and health potions
_DEFAULT_ABILITIES: list[tuple] = [
    # Defensive CDs
    (48707, "Anti-Magic Shell", "defensive_cd"),
    (48792, "Icebound Fortitude", "defensive_cd"),
    (198589, "Blur", "defensive_cd"),
    (49039,  "Lichborne", "defensive_cd"),
    (22812, "Barkskin", "defensive_cd"),
    (61336, "Survival Instincts", "defensive_cd"),
    (5487,  "Bear Form",          "defensive_cd", "Balance,Feral,Restoration"),   # Guardians live in it
    (22842, "Frenzied Regeneration", "defensive_cd", "Balance,Feral,Restoration"),  # casts only: the low-HP auto-trigger has no cast event
    (363916, "Rewind", "defensive_cd"),
    (342245, "Alter Time", "defensive_cd"),
    (45438,  "Ice Block",  "defensive_cd"),
    (414658, "Ice Cold",   "defensive_cd"),
    (235450, "Prismatic Barrier", "defensive_cd"),
    (235313, "Blazing Barrier", "defensive_cd"),
    (11426, "Ice Barrier", "defensive_cd"),
    (243435, "Fortifying Brew", "defensive_cd"),
    (122470, "Touch of Karma", "defensive_cd"),
    (116849, "Life Cocoon", "defensive_cd"),
    (642, "Divine Shield", "defensive_cd"),
    (184662, "Shield of Vengeance", "defensive_cd"),
    (498, "Divine Protection", "defensive_cd"),
    (47585, "Dispersion", "defensive_cd"),
    (586, "Fade", "defensive_cd"),
    (19236, "Desperate Prayer", "defensive_cd"),
    (1966, "Feint", "defensive_cd"),
    (31224, "Cloak of Shadows", "defensive_cd"),
    (5277, "Evasion", "defensive_cd"),
    (185311, "Crimson Vial", "defensive_cd"),
    (108271, "Astral Shift", "defensive_cd"),
    (104773, "Unending Resolve",  "defensive_cd"),
    (55233,  "Vampiric Blood",    "defensive_cd"),
    (108416, "Dark Pact", "defensive_cd"),
    (118038, "Die by the Sword",   "defensive_cd"),
    (386208, "Defensive Stance",   "defensive_cd", "Fury,Arms"),
    (871,    "Shield Wall",        "defensive_cd"),
    (12975,  "Last Stand",         "defensive_cd"),
    (31850,  "Ardent Defender",    "defensive_cd"),
    (86659,  "Guardian of Ancient Kings", "defensive_cd"),
    (23920, "Spell Reflection", "defensive_cd"),
    (186265, "Aspect of the Turtle",    "defensive_cd"),
    (109304, "Exhilaration",            "defensive_cd"),
    (264735, "Survival of the Fittest", "defensive_cd"),
    (53480, "Roar of Sacrifice",        "defensive_cd"),
    (1022,   "Blessing of Protection",  "defensive_cd"),
    (6940,   "Blessing of Sacrifice",   "defensive_cd"),
    (204018, "Blessing of Spellwarding","defensive_cd"),
    (184364, "Enraged Regeneration",    "defensive_cd"),
    (97462,  "Rallying Cry",            "defensive_cd"),
    (33206,  "Pain Suppression",        "defensive_cd"),
    (122783, "Diffuse Magic",          "defensive_cd"),
    # HP pots — healthstones and current-expansion health potions
    # These are fetched via WCL Healing dataType (they register as heals, not casts)
    (5512,    "Healthstone",              "hp_pot"),
    (6262,    "Healthstone",              "hp_pot"),
    (452930,  "Demonic Healthstone",      "hp_pot"),
    (387636,  "Soulburn: Healthstone",    "hp_pot"),
    (1234768, "Silvermoon Health Potion", "hp_pot"),
    (404840,  "Stinky Bright Potion",     "hp_pot"),
    # Passive procs and self-buffs — tracked via WCL Buffs dataType (applybuff events)
    (193065, "Protective Light", "defensive_cd", "Shadow", "buff"),
    (87023,  "Cauterize",        "defensive_cd", None,     "buff"),
]


_HP_POT_CATEGORIES = {"hp_pot"}


def _seed_tracked_abilities(db) -> None:
    """Adds any ability from the list that isn't tracked yet (so new entries reach an existing DB)."""
    tracked = {aid for (aid,) in db.query(TrackedAbility.ability_id).all()}
    for entry in _DEFAULT_ABILITIES:
        ability_id, ability_name, category = entry[0], entry[1], entry[2]
        if ability_id in tracked:
            continue
        spec_filter = entry[3] if len(entry) > 3 else None
        if len(entry) > 4:
            wcl_data_type = entry[4]
        elif category in _HP_POT_CATEGORIES:
            wcl_data_type = "heal"
        else:
            wcl_data_type = "cast"
        db.add(TrackedAbility(
            ability_id=ability_id,
            ability_name=ability_name,
            category=category,
            wcl_data_type=wcl_data_type,
            spec_filter=spec_filter,
        ))
    db.commit()


def _migrate_db() -> None:
    """Bring the local database up to the latest schema (creates it on first run)."""
    cfg = Config(str(PROJECT_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(PROJECT_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", settings.database_url)
    cfg.attributes["skip_logging_config"] = True   # keep the app's own logging setup
    command.upgrade(cfg, "head")


@asynccontextmanager
async def lifespan(app: FastAPI):
    _migrate_db()
    with SessionLocal() as db:
        _seed_tracked_abilities(db)
        merge_renamed(db)
        interrupted_improve_analyses(db)
    auto_importer.start()   # does nothing until switched on (Ingest dropdown)
    yield


app = FastAPI(title="Raid Review", lifespan=lifespan)

# Session cookie only carries flash messages, so a fresh key per launch is fine.
app.add_middleware(SessionMiddleware, secret_key=secrets.token_hex(32), same_site="lax")

@app.middleware("http")
async def no_stale_static(request, call_next):
    # The desktop window keeps its browser cache between launches (so the WCL login
    # persists); make it revalidate our own JS/CSS so updates show up immediately.
    response = await call_next(request)
    if request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")

app.include_router(dashboard.router)
app.include_router(raiders.router)
app.include_router(tools.router)
app.include_router(mechanics.router)
app.include_router(bosses.router)
app.include_router(wcl.router)
app.include_router(improve.router)
app.include_router(guild_check.router)
