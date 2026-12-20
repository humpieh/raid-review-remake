import os
import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app import guilds
from app.config import APP_DIR
from app.db_setup import prepare_guild
from app.routers import bosses, dashboard, guilds as guilds_router, improve, mechanics, raiders, system, tools, wcl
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

# The desktop app's session cookie only carries flash messages, so a fresh key per launch is fine. A hosted
# deployment has several instances and also keeps the Warcraft Logs sign-in check in the cookie, so its host
# supplies SESSION_SECRET (and the cookie is then HTTPS-only).
_session_secret = os.environ.get("SESSION_SECRET")
app.add_middleware(SessionMiddleware, secret_key=_session_secret or secrets.token_hex(32), same_site="lax",
                   https_only=bool(_session_secret))

@app.middleware("http")
async def no_stale_static(request, call_next):
    # The desktop window keeps its browser cache between launches (so the WCL login
    # persists); make it revalidate our own JS/CSS so updates show up immediately.
    response = await call_next(request)
    if request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


# Paths that work before any guild is tracked (the welcome page and what it needs).
_NO_GUILD_OK = ("/static/", "/welcome", "/guilds/add", "/auth/wcl/", "/settings/wcl-client", "/api/system/")


@app.middleware("http")
async def needs_a_guild(request, call_next):
    if not request.url.path.startswith(_NO_GUILD_OK) and not guilds.all_guilds():
        if request.method == "GET" and "text/html" in request.headers.get("accept", ""):
            return RedirectResponse(url="/welcome", status_code=302)
        return JSONResponse({"detail": "No guild is tracked yet."}, status_code=409)
    return await call_next(request)


# Until officer logins exist (phase 2), a hosted deployment can be kept private with an ACCESS_KEY from its host:
# a visitor opens the site once with ?key=<ACCESS_KEY> and gets a cookie. The desktop app sets no key.
@app.middleware("http")
async def needs_access_key(request, call_next):
    access_key = os.environ.get("ACCESS_KEY", "")
    if not access_key or request.url.path.startswith(("/static/", "/api/system/", "/auth/wcl/")):
        return await call_next(request)
    if secrets.compare_digest(request.cookies.get("rr_access", "").encode(), access_key.encode()):
        return await call_next(request)
    if secrets.compare_digest(request.query_params.get("key", "").encode(), access_key.encode()):
        response = await call_next(request)
        response.set_cookie("rr_access", access_key, httponly=True, secure=True, samesite="lax")
        return response
    return PlainTextResponse("Raid Review isn't public yet.", status_code=403)


app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")

app.include_router(dashboard.router)
app.include_router(raiders.router)
app.include_router(tools.router)
app.include_router(mechanics.router)
app.include_router(bosses.router)
app.include_router(wcl.router)
app.include_router(improve.router)
app.include_router(guilds_router.router)
app.include_router(system.router)
