import logging
import os
import secrets
import sys
from contextlib import asynccontextmanager
from urllib.parse import quote

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app import difficulty, guilds, store
from app.config import APP_DIR, PROJECT_DIR
from app.db_setup import is_current, prepare_guild
from app.dependencies import home_path
from app.routers import (auth, bosses, dashboard, guilds as guilds_router, improve, mechanics, raiders, rule_tester,
                         system, tools, view, wcl)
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
        auto_importer.start()    # does nothing until switched on (the Ingest page, per guild); hosted: the
        #                           minute trigger checks (app/routers/system.py)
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


# The desktop app's session cookie carries nothing that has to outlive a launch, so a fresh key per launch is
# fine. A hosted deployment has several instances and also keeps the Warcraft Logs sign-in check in the cookie,
# so its host supplies SESSION_SECRET (and the cookie is then HTTPS-only).
_session_secret = os.environ.get("SESSION_SECRET")
app.add_middleware(SessionMiddleware, secret_key=_session_secret or secrets.token_hex(32), same_site="lax",
                   https_only=bool(_session_secret))


@app.middleware("http")
async def no_stale_static(request, call_next):
    # The desktop window keeps its browser cache between launches (so the WCL login persists); make it revalidate
    # our own files, the app's included (its index names the build's script files), so an update shows at once.
    response = await call_next(request)
    if request.url.path.startswith(("/static/", "/live")):
        response.headers["Cache-Control"] = "no-cache"
    return response


# Paths that work before any guild is tracked (the welcome page and what it needs).
_NO_GUILD_OK = ("/static/", "/welcome", "/guilds/add", "/auth/", "/settings/wcl-client", "/view/difficulty",
                 "/api/officers", "/live/", "/api/system/")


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

# The Angular app (web/, built with `ng build`) is the interface, on the hosted site and in the desktop window
# alike (app/desktop.py, app/dependencies.py: front_path). Built files aren't kept in git: the deploy script and
# the portable build refuse to go without them; run from source without them, /live/ says how to make them.
# The desktop app's stand-in for the app's service worker (worker_that_leaves_on_the_desktop below): one that
# removes itself.
_WORKER_THAT_LEAVES = """\
// The desktop app's stand-in for the app's service worker (app/main.py): one that removes itself. A browser
// replaces a registered worker only with a script at its own address, so this is what a window that registered
// the real one with an earlier build gets when it asks again. The caches go first, once the worker this one
// replaced has finished its last writes (a worker is stopped once its registration is gone, so nothing may be
// left for after that); then the registration, so that nothing can keep it; then the pages it served are
// loaded again from the app. A browser may not ask for a day (it keeps the real one in its ordinary cache),
// so the app itself removes the registration too when it starts (web/src/app/core/service-worker.ts).
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    const pages = await self.clients.matchAll({ type: 'window' });
    await new Promise((resolve) => setTimeout(resolve, 2000));
    for (const key of await caches.keys()) await caches.delete(key);
    await self.registration.unregister();
    for (const page of pages) {
      try { await page.navigate(page.url); } catch (error) { /* already loading, or going away */ }
    }
  })());
});
"""

_angular = PROJECT_DIR / "web" / "dist" / "raid-review-web" / "browser"
if (_angular / "index.html").is_file():      # a build that failed half-way leaves the folder without it
    if not store.hosted():

        @app.get("/live", include_in_schema=False)
        def desktop_app_page_without_slash() -> RedirectResponse:
            return RedirectResponse(url="/live/")

        @app.get("/live/", include_in_schema=False)
        def desktop_app_page() -> HTMLResponse:
            """The built app's page, marked as shown in the desktop window: the app reads the mark when it starts and
            then registers no service worker and removes one that an earlier build left (web/src/app/core/
            service-worker.ts), so the app on screen is always the one on the disk."""
            page = (_angular / "index.html").read_text(encoding="utf-8")
            return HTMLResponse(page.replace("<head>", '<head>\n<meta name="raid-review-desktop" content="1">', 1),
                                headers={"Cache-Control": "no-cache"})

        @app.get("/live/ngsw-worker.js", include_in_schema=False)
        def worker_that_leaves_on_the_desktop() -> Response:
            """The desktop window keeps its storage between launches and its server is on the same computer, so the
            app's service worker has nothing to cache for it: a stored shell would only outlive an update. The
            browser replaces a registered worker only with a script at its own address, and a window that ran an
            earlier build (until 31 December 2026) still holds the real one: this takes its place, removes itself
            and its caches, and loads the pages it served again. (The hosted site keeps the real worker.)"""
            return Response(_WORKER_THAT_LEAVES, media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    app.mount("/live", StaticFiles(directory=_angular, html=True), name="live")
else:

    @app.get("/live/{path:path}", response_class=HTMLResponse, include_in_schema=False)
    def app_not_built(path: str) -> HTMLResponse:
        return HTMLResponse(
            "<!doctype html><html lang=\"en\"><meta charset=\"utf-8\"><title>Raid Review</title>"
            "<body style=\"font-family:system-ui,sans-serif;max-width:34rem;margin:15vh auto;padding:0 1rem;line-height:1.5\">"
            "<h1>Raid Review's pages are not built</h1>"
            "<p>The pages are the Angular app in <code>web/</code>, and its build (<code>web/dist</code>) is missing. "
            "In the repository, run:</p><pre>cd web\nnpm install\nnpm run build</pre>"
            "<p>then load this page again.</p></body></html>")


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
