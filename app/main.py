import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app import guilds
from app.config import APP_DIR
from app.db_setup import prepare_guild
from app.routers import bosses, dashboard, guilds as guilds_router, improve, mechanics, raiders, tools, wcl
from app.services.auto_import import auto_importer


@asynccontextmanager
async def lifespan(app: FastAPI):
    for g in guilds.all_guilds():
        prepare_guild(g.id)
    auto_importer.start()   # does nothing until switched on (Ingest dropdown, per guild)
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
app.include_router(guilds_router.router)
