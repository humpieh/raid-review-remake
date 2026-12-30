import logging
import os
import secrets
import sys
from contextlib import asynccontextmanager
from urllib.parse import quote

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app import difficulty, guilds, store
from app.config import APP_DIR, PROJECT_DIR
from app.db_setup import is_current, prepare_guild
from app.dependencies import home_path
from app.routers import (auth, bosses, dashboard, guilds as guilds_router, improve, mechanics, raiders, rule_tester,
                         system, tools, view, wcl)
from app.services import updates
from app.services import officers
from app.services.auto_import import auto_importer


def _prepare_hosted() -> None:
    """A hosted server instance starting (app/store.py): its log goes to the platform's, the storage tables
    exist, and every guild's schema is at the latest migration. A guild that is up to date costs one query;
    any other is migrated, one server at a time (app/db_setup.py)."""
    logging.basicConfig(level=logging.INFO, stream=sys.stdout,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    store.create_all()
    for g in guilds.all_guilds():
        if not is_current(g.id):
            prepare_guild(g.id)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if store.hosted():
        _prepare_hosted()
    else:
        for g in guilds.all_guilds():
            prepare_guild(g.id)
    if not store.hosted():
        auto_importer.start()   # does nothing until switched on (Ingest dropdown, per guild); hosted: the
        #                           minute trigger checks (app/routers/system.py)
    updates.start()         # installed app only: is there a newer release?
    yield


app = FastAPI(title="Raid Review", lifespan=lifespan)


@app.middleware("http")
async def this_request_guild(request, call_next):
    """During this request, the guild the app shows is the one its visitor picked (kept in their session,
    app/guilds.py), and so is the difficulty of the pulls (app/difficulty.py). Added before the session
    middleware, so it runs inside it: the session exists by the time this reads it."""
    guild_token = guilds.use_guild(request.session.get("guild"))
    view_token = difficulty.use(request.session.get(difficulty.SESSION_KEY))
    try:
        return await call_next(request)
    finally:
        guilds.forget_guild(guild_token)
        difficulty.forget(view_token)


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
_NO_GUILD_OK = ("/static/", "/welcome", "/guilds/add", "/auth/", "/settings/wcl-client", "/view/difficulty",
                 "/officers", "/api/officers", "/live/", "/api/system/")


@app.middleware("http")
async def needs_a_guild(request, call_next):
    if not request.url.path.startswith(_NO_GUILD_OK) and not guilds.all_guilds():
        if request.method == "GET" and "text/html" in request.headers.get("accept", ""):
            return RedirectResponse(url="/welcome", status_code=302)
        return JSONResponse({"detail": "No guild is tracked yet."}, status_code=409)
    return await call_next(request)


# Officers (hosted): once the first one exists, the site is open to signed-in officers only
# (app/routers/auth.py); until then the access key below guards it. A page sends a visitor to the sign-in
# page, anything else answers 401. An officer who still has a temporary password changes it first.
_OPEN_WITHOUT_SIGNING_IN = ("/static/", "/api/system/", "/auth/login", "/favicon.ico")
_WITH_A_TEMPORARY_PASSWORD = ("/auth/password", "/auth/logout")
# For admins only: the combat-log watcher's report of an ended pull, and the rule tester's answers. The
# Angular app at /live/ is for every signed-in officer; its /watcher and /rule-tester pages redirect anyone
# who is not an admin. (path prefix, what it is, for the answer).
_ADMIN_ONLY = (("/wcl/live/pull-ended", "the combat-log watcher"), ("/api/rule-tester/", "the rule tester"))


@app.middleware("http")
async def needs_officer(request, call_next):
    if not store.hosted() or not store.officers_exist():
        return await call_next(request)
    path = request.url.path
    token = request.cookies.get(auth.COOKIE, "")
    found = store.find_session(officers.token_hash(token)) if token else None
    if found:
        request.state.officer = found["officer"]
    if path.startswith(_OPEN_WITHOUT_SIGNING_IN):
        return await call_next(request)
    page = request.method == "GET" and "text/html" in request.headers.get("accept", "")
    if not found:
        if page:
            return RedirectResponse(f"/auth/login?next={quote(path)}", status_code=302)
        return JSONResponse({"detail": "Sign in to Raid Review."}, status_code=401)
    if found["officer"].get("must_change_password") and not path.startswith(_WITH_A_TEMPORARY_PASSWORD):
        if page:
            return RedirectResponse("/auth/password", status_code=302)
        return JSONResponse({"detail": "Change your password first."}, status_code=403)
    # The watcher's report of an ended pull and the rule tester are for admins only (the Angular app at
    # /live/ is for every signed-in officer; its /watcher and /rule-tester pages redirect anyone who is not).
    for prefix, what in _ADMIN_ONLY:
        if path.startswith(prefix) and not found["officer"].get("is_admin"):
            if page:
                return RedirectResponse(home_path(), status_code=302)
            return JSONResponse({"detail": f"Only an admin can use {what}."}, status_code=403)
    response = await call_next(request)
    if found["renewed"]:      # back after a while: the cookie lasts SESSION_DAYS from now
        response.set_cookie(auth.COOKIE, token, max_age=store.SESSION_DAYS * 86400, httponly=True,
                            secure=auth.secure_cookie(request), samesite="lax", path="/")
    return response


# Before the first officer exists, a hosted deployment is kept private with an ACCESS_KEY from its host:
# a visitor opens the site once with ?key=<ACCESS_KEY> and gets a cookie, and can then create the first
# officer. Once one exists, officers sign in instead (needs_officer) and the key opens nothing. The desktop
# app sets no key.
@app.middleware("http")
async def needs_access_key(request, call_next):
    if store.hosted() and store.officers_exist():
        return await call_next(request)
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


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(APP_DIR / "static" / "favicon.ico", media_type="image/x-icon")


app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")

# The Angular app (web/, built with `ng build`): the hosted site's default interface (app/dependencies.py:
# front_path), with the log watcher of live mode in it (app/services/live_import.py). Built files aren't kept
# in git, so it is served when a build is there; the deploy script refuses a deployment without them.
_angular = PROJECT_DIR / "web" / "dist" / "raid-review-web" / "browser"
if _angular.is_dir():
    app.mount("/live", StaticFiles(directory=_angular, html=True), name="live")

app.include_router(dashboard.router)
app.include_router(raiders.router)
app.include_router(tools.router)
app.include_router(mechanics.router)
app.include_router(bosses.router)
app.include_router(wcl.router)
app.include_router(improve.router)
app.include_router(guilds_router.router)
app.include_router(view.router)
app.include_router(auth.router)
app.include_router(system.router)
app.include_router(rule_tester.router)
