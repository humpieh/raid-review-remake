"""Officers: who may use the hosted site (app/store.py, app/services/officers.py).

Before the first officer exists, the access key guards the site (app/main.py) and lets its holder create the
first admin here (GET /auth/setup). From then on everyone signs in with a username and a password; a sign-in
lasts SESSION_DAYS and starts over whenever the officer returns. Admins manage the others on the app's Officers
page (/live/#/officers, where the first admin lands; the server-rendered /officers page and its forms are still
there): a new officer starts with a temporary password made up for them, which they must change at their first
sign-in. These pages are the way in: where they lead afterwards is home (app/dependencies.py: home_path).

The desktop app has one user and no sign-in: these pages send it back to the dashboard.
"""
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from app import store
from app.dependencies import front_path, home_path, pop_flash
from app.services import officers
from app.templating import templates

logger = logging.getLogger(__name__)
router = APIRouter()

COOKIE = "rr_officer"
_LOCK_MINUTES = 15
_NOTICE = "officers_notice"           # shown once on the next officers page


def secure_cookie(request: Request) -> bool:
    """The cookie is HTTPS-only whenever the visitor really came in over HTTPS (behind the host's proxy too)."""
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"


def _signed_in(request: Request) -> Optional[dict]:
    return getattr(request.state, "officer", None)


def _safe_next(url: str) -> str:
    """Where to go after signing in: only a page of this site (anything else is home)."""
    return url if url.startswith("/") and not url.startswith("//") and not url.startswith("/auth/") else home_path()


def _after_sign_in(officer: dict, nxt: str) -> str:
    return "/auth/password" if officer.get("must_change_password") else _safe_next(nxt)


def _sign_in(request: Request, response, officer: dict) -> None:
    token = officers.new_token()
    store.open_session(officers.token_hash(token), officer["id"], request.headers.get("user-agent", "")[:200])
    response.set_cookie(COOKIE, token, max_age=store.SESSION_DAYS * 86400, httponly=True,
                        secure=secure_cookie(request), samesite="lax", path="/")


def _locked(officer: Optional[dict]) -> bool:
    until = (officer or {}).get("locked_until")
    if not until:
        return False
    if until.tzinfo is None:
        until = until.replace(tzinfo=timezone.utc)
    return until > datetime.now(timezone.utc)


# --- Signing in and out ----------------------------------------------------------------------------------------

@router.get("/auth/login")
def login_page(request: Request, next: str = ""):
    if not store.hosted():
        return RedirectResponse("/dashboard", status_code=302)
    if not store.officers_exist():
        return RedirectResponse("/auth/setup", status_code=302)
    signed_in = _signed_in(request)
    if signed_in:
        return RedirectResponse(_after_sign_in(signed_in, next), status_code=302)
    return templates.TemplateResponse(request, "auth_login.html",
                                      {"error": None, "next": _safe_next(next), "username": ""})


@router.post("/auth/login")
async def login(request: Request):
    form = await request.form()
    username, password = str(form.get("username", "")), str(form.get("password", ""))
    nxt = _safe_next(str(form.get("next", "")))

    def again(error: str):
        return templates.TemplateResponse(request, "auth_login.html",
                                          {"error": error, "next": nxt, "username": username}, status_code=401)

    if not store.hosted():
        return RedirectResponse("/dashboard", status_code=303)
    if not store.officers_exist():
        return RedirectResponse("/auth/setup", status_code=303)
    officer = store.officer_by_name(username.strip().lower())
    locked = _locked(officer)
    # The password is checked whether or not the username exists: the time taken tells nothing.
    right = officers.check_password(password, officer["password_hash"] if officer else None)
    if officer is None or officer["disabled"]:
        logger.warning("Sign-in refused: unknown or disabled officer %r from %s", username.strip().lower()[:64],
                       request.client.host if request.client else "?")
        return again("Wrong username or password.")
    if locked:
        return again(f"Too many wrong passwords. Try again in a few minutes.")
    if not right:
        failed = (officer["failed_attempts"] or 0) + 1
        store.update_officer(officer["id"], failed_attempts=0 if failed >= store._LOCK_AFTER else failed,
                             locked_until=(datetime.now(timezone.utc) + timedelta(minutes=_LOCK_MINUTES)
                                           if failed >= store._LOCK_AFTER else None))
        return again(f"Wrong username or password. {store._LOCK_AFTER - failed} tries left."
                     if failed < store._LOCK_AFTER else "Wrong username or password. Locked for 15 minutes.")
    store.update_officer(officer["id"], failed_attempts=0, locked_until=None,
                         signed_in_at=datetime.now(timezone.utc))
    response = RedirectResponse(_after_sign_in(officer, nxt), status_code=303)
    _sign_in(request, response, officer)
    return response


@router.post("/auth/logout")
def logout(request: Request):
    token = request.cookies.get(COOKIE)
    if token:
        store.end_session(officers.token_hash(token))
    response = RedirectResponse("/auth/login", status_code=303)
    response.delete_cookie(COOKIE, path="/")
    return response


# --- Passwords -------------------------------------------------------------------------------------------------

@router.get("/auth/password")
def password_page(request: Request):
    officer = _signed_in(request)
    if not store.hosted() or not officer:
        return RedirectResponse("/dashboard", status_code=302)
    return templates.TemplateResponse(request, "auth_password.html",
                                      {"error": None, "forced": bool(officer.get("must_change_password")),
                                       "username": officer["username"]})


@router.post("/auth/password")
async def change_password(request: Request):
    officer = _signed_in(request)
    if not store.hosted() or not officer:
        return RedirectResponse("/dashboard", status_code=303)
    form = await request.form()
    current, new, again = (str(form.get(k, "")) for k in ("current", "password", "again"))
    forced = bool(officer.get("must_change_password"))
    error = (officers.password_problem(new) or (None if new == again else "The two new passwords differ.")
             or (None if forced or officers.check_password(current, officer["password_hash"])
                 else "The current password is wrong."))
    if error:
        return templates.TemplateResponse(request, "auth_password.html",
                                          {"error": error, "forced": forced, "username": officer["username"]},
                                          status_code=400)
    store.update_officer(officer["id"], password_hash=officers.hash_password(new), must_change_password=False)
    return RedirectResponse(home_path(), status_code=303)


# --- The first officer -----------------------------------------------------------------------------------------

@router.get("/auth/setup")
def setup_page(request: Request):
    if not store.hosted():
        return RedirectResponse("/dashboard", status_code=302)
    if store.officers_exist():
        return RedirectResponse("/auth/login", status_code=302)
    return templates.TemplateResponse(request, "auth_setup.html", {"error": None, "username": ""})


@router.post("/auth/setup")
async def setup(request: Request):
    if not store.hosted():
        return RedirectResponse("/dashboard", status_code=302)
    if store.officers_exist():
        return RedirectResponse("/auth/login", status_code=302)
    form = await request.form()
    username = str(form.get("username", "")).strip()
    password, again = str(form.get("password", "")), str(form.get("again", ""))
    error = (officers.username_problem(username) or officers.password_problem(password)
             or (None if password == again else "The two passwords differ."))
    if error:
        return templates.TemplateResponse(request, "auth_setup.html",
                                          {"error": error, "username": username}, status_code=400)
    first = store.add_officer(username.lower(), officers.hash_password(password), is_admin=True)
    store.update_officer(first["id"], must_change_password=False, signed_in_at=datetime.now(timezone.utc))
    response = RedirectResponse(front_path() + "#/officers", status_code=303)   # the app's Officers page
    _sign_in(request, response, store.officer_by_id(first["id"]))
    return response


# --- Admin: the other officers ---------------------------------------------------------------------------------

def _admin(request: Request) -> dict:
    officer = _signed_in(request)
    if not officer or not officer.get("is_admin"):
        raise HTTPException(status_code=403, detail="Only an admin can manage officers.")
    return officer


@router.get("/officers")
def officers_page(request: Request):
    if not store.hosted():
        return RedirectResponse("/dashboard", status_code=302)
    me = _admin(request)
    notice = request.session.pop(_NOTICE, None)
    return templates.TemplateResponse(request, "officers.html",
                                      {"officers": store.officers(), "me": me, "notice": notice,
                                       "flash_messages": pop_flash(request)})


def _to_officers(request: Request, notice: str):
    request.session[_NOTICE] = notice
    return RedirectResponse("/officers", status_code=303)


@router.post("/officers/add")
async def add_officer(request: Request):
    _admin(request)
    form = await request.form()
    username = str(form.get("username", "")).strip().lower()
    problem = officers.username_problem(username) or (None if not store.officer_by_name(username)
                                                      else "There is an officer with that username already.")
    if problem:
        return _to_officers(request, f"Not added: {problem}")
    temporary = officers.temporary_password()
    store.add_officer(username, officers.hash_password(temporary))
    return _to_officers(request, f"{username} can sign in with the temporary password {temporary}. "
                                 "They must change it at their first sign-in. It is not shown again.")


@router.post("/officers/{officer_id}/password")
async def new_temporary_password(request: Request, officer_id: int):
    _admin(request)
    officer = store.officer_by_id(officer_id)
    if not officer:
        raise HTTPException(status_code=404, detail="Unknown officer.")
    temporary = officers.temporary_password()
    store.update_officer(officer_id, password_hash=officers.hash_password(temporary), must_change_password=True,
                         failed_attempts=0, locked_until=None)
    store.end_sessions(officer_id)
    return _to_officers(request, f"{officer['username']} has a new temporary password: {temporary}. "
                                 "Their sign-ins were ended; they must change it at their next sign-in.")


@router.post("/officers/{officer_id}/admin")
async def toggle_admin(request: Request, officer_id: int):
    me = _admin(request)
    officer = store.officer_by_id(officer_id)
    if not officer:
        raise HTTPException(status_code=404, detail="Unknown officer.")
    if officer["is_admin"] and store.admin_count() <= 1:
        return _to_officers(request, "Not changed: someone has to be the admin.")
    store.update_officer(officer_id, is_admin=not officer["is_admin"])
    return _to_officers(request, f"{officer['username']} is {'now an admin' if not officer['is_admin'] else 'no longer an admin'}.")


@router.post("/officers/{officer_id}/disabled")
async def toggle_disabled(request: Request, officer_id: int):
    me = _admin(request)
    officer = store.officer_by_id(officer_id)
    if not officer:
        raise HTTPException(status_code=404, detail="Unknown officer.")
    if not officer["disabled"] and (officer["id"] == me["id"] or (officer["is_admin"] and store.admin_count() <= 1)):
        return _to_officers(request, "Not changed: you can't disable yourself, and an admin has to stay.")
    store.update_officer(officer_id, disabled=not officer["disabled"])
    if not officer["disabled"]:
        store.end_sessions(officer_id)
    return _to_officers(request, f"{officer['username']} {'can sign in again' if officer['disabled'] else 'was disabled; their sign-ins were ended'}.")


@router.post("/officers/{officer_id}/sessions")
async def end_sessions(request: Request, officer_id: int):
    _admin(request)
    officer = store.officer_by_id(officer_id)
    if not officer:
        raise HTTPException(status_code=404, detail="Unknown officer.")
    return _to_officers(request, f"{store.end_sessions(officer_id)} sign-in(s) of {officer['username']} were ended.")


# --- The Angular app's officer management (same rules, JSON instead of redirects) ---------------------------------

def _officer_json(row: dict) -> dict:
    """What the officer list shows; never the password hash or the lockout bookkeeping."""
    return {"id": row["id"], "username": row["username"], "is_admin": bool(row["is_admin"]),
            "disabled": bool(row["disabled"]), "must_change_password": bool(row["must_change_password"]),
            "sessions": row.get("sessions", 0), "signed_in_at": row.get("signed_in_at"),
            "created_at": row.get("created_at")}


def _officers_json() -> list[dict]:
    return [_officer_json(row) for row in store.officers()]


@router.get("/api/officers")
def officers_json(request: Request):
    me = _admin(request)
    return {"me": {"id": me["id"], "username": me["username"]}, "officers": _officers_json()}


class OfficerNameRequest(BaseModel):
    username: str


@router.post("/api/officers/add")
async def add_officer_json(request: Request, body: OfficerNameRequest):
    _admin(request)
    username = body.username.strip().lower()
    problem = officers.username_problem(username) or (None if not store.officer_by_name(username)
                                                      else "There is an officer with that username already.")
    if problem:
        raise HTTPException(status_code=400, detail=problem)
    temporary = officers.temporary_password()
    store.add_officer(username, officers.hash_password(temporary))
    return {"ok": True, "temporary": temporary, "officers": _officers_json(),
            "message": f"{username} can sign in with the temporary password {temporary}. "
                       "They must change it at their first sign-in."}


@router.post("/api/officers/{officer_id}/password")
def new_temporary_password_json(request: Request, officer_id: int):
    _admin(request)
    officer = store.officer_by_id(officer_id)
    if not officer:
        raise HTTPException(status_code=404, detail="Unknown officer.")
    temporary = officers.temporary_password()
    store.update_officer(officer_id, password_hash=officers.hash_password(temporary), must_change_password=True,
                         failed_attempts=0, locked_until=None)
    store.end_sessions(officer_id)
    return {"ok": True, "temporary": temporary, "officers": _officers_json(),
            "message": f"{officer['username']} has a new temporary password: {temporary}. "
                       "Their sign-ins were ended; they must change it at their next sign-in."}


@router.post("/api/officers/{officer_id}/admin")
def toggle_admin_json(request: Request, officer_id: int):
    _admin(request)
    officer = store.officer_by_id(officer_id)
    if not officer:
        raise HTTPException(status_code=404, detail="Unknown officer.")
    if officer["is_admin"] and store.admin_count() <= 1:
        raise HTTPException(status_code=400, detail="Not changed: someone has to be the admin.")
    store.update_officer(officer_id, is_admin=not officer["is_admin"])
    return {"ok": True, "officers": _officers_json(),
            "message": f"{officer['username']} is {'now an admin' if not officer['is_admin'] else 'no longer an admin'}."}


@router.post("/api/officers/{officer_id}/disabled")
def toggle_disabled_json(request: Request, officer_id: int):
    me = _admin(request)
    officer = store.officer_by_id(officer_id)
    if not officer:
        raise HTTPException(status_code=404, detail="Unknown officer.")
    if not officer["disabled"] and (officer["id"] == me["id"] or (officer["is_admin"] and store.admin_count() <= 1)):
        raise HTTPException(status_code=400, detail="Not changed: you can't disable yourself, and an admin has to stay.")
    store.update_officer(officer_id, disabled=not officer["disabled"])
    if not officer["disabled"]:
        store.end_sessions(officer_id)
    return {"ok": True, "officers": _officers_json(),
            "message": f"{officer['username']} {'can sign in again' if officer['disabled'] else 'was disabled; their sign-ins were ended'}."}


@router.post("/api/officers/{officer_id}/sessions")
def end_sessions_json(request: Request, officer_id: int):
    _admin(request)
    officer = store.officer_by_id(officer_id)
    if not officer:
        raise HTTPException(status_code=404, detail="Unknown officer.")
    ended = store.end_sessions(officer_id)
    return {"ok": True, "officers": _officers_json(),
            "message": f"{ended} sign-in(s) of {officer['username']} were ended."}
