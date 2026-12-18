import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app import guilds
from app.config import APP_DIR
from app.db_setup import prepare_guild
from app.routers import bosses, dashboard, guilds as guilds_router, improve, mechanics, raiders, tools, wcl
from app.services import updates
from app.services.auto_import import auto_importer


@asynccontextmanager
async def lifespan(app: FastAPI):
    for g in guilds.all_guilds():
        prepare_guild(g.id)
    auto_importer.start()   # does nothing until switched on (Ingest dropdown, per guild)
    updates.start()         # installed app only: is there a newer release?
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


# Paths that work before any guild is tracked (the welcome page and what it needs).
_NO_GUILD_OK = ("/static/", "/welcome", "/guilds/add", "/auth/wcl/", "/settings/wcl-client")


@app.middleware("http")
async def needs_a_guild(request, call_next):
    if not request.url.path.startswith(_NO_GUILD_OK) and not guilds.all_guilds():
        if request.method == "GET" and "text/html" in request.headers.get("accept", ""):
            return RedirectResponse(url="/welcome", status_code=302)
        return JSONResponse({"detail": "No guild is tracked yet."}, status_code=409)
    return await call_next(request)


app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")

app.include_router(dashboard.router)
app.include_router(raiders.router)
app.include_router(tools.router)
app.include_router(mechanics.router)
app.include_router(bosses.router)
app.include_router(wcl.router)
app.include_router(improve.router)
app.include_router(guilds_router.router)
