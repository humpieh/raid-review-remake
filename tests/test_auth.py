"""Officer sign-in on the hosted site (app/routers/auth.py, app/main.py, app/services/officers.py).

The storage functions are faked here, so these run everywhere without PostgreSQL; the real tables are exercised
by tests/test_hosted_postgres.py when RAIDREVIEW_TEST_DATABASE_URL is set.
"""
import contextlib
import re
from collections import Counter
from html import unescape
from unittest.mock import patch
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import difficulty, guilds, store
from app.main import app
from app.services import officers

HTTPS = "https://testserver"
_TEMP = re.compile(r"temporary password:? ([A-Z][2-9][a-z2-9]{14})")
_hashes: dict[str, str] = {}


def _hash(password: str) -> str:
    if password not in _hashes:
        _hashes[password] = officers.hash_password(password)
    return _hashes[password]


class FakeHosted:
    """The hosted storage's officer and storage functions, in memory."""

    def __init__(self):
        self.officer_rows: dict[int, dict] = {}
        self.session_rows: dict[str, dict] = {}
        self.settings: dict[str, object] = {}
        self._seq = 0

    def hosted(self):
        return True

    # Guilds/settings: no guilds tracked, so the guild checks pass and the sidebar shows "No guild".
    def list_guilds(self):
        return []

    def put_guild(self, data):
        pass

    def delete_guild(self, guild_id):
        pass

    def drop_schema(self, guild_id):
        pass

    def get_setting(self, key):
        return self.settings.get(key)

    def put_setting(self, key, value):
        self.settings[key] = value

    def delete_setting(self, key):
        self.settings.pop(key, None)

    def cache_get(self, guild_id, key):
        return None

    def cache_put(self, guild_id, report_code, key, data):
        pass

    def cache_sync_report(self, guild_id, report_code, end_time):
        pass

    # Officers (app/store.py).
    def officers_exist(self):
        return bool(self.officer_rows)

    def officers(self):
        now = datetime.now(timezone.utc)
        counts = Counter(s["officer_id"] for s in self.session_rows.values() if s["expires_at"] > now)
        return [{**dict(o), "sessions": counts.get(o["id"], 0)}
                for o in sorted(self.officer_rows.values(), key=lambda r: r["id"])]

    def officer_by_name(self, username):
        return next((dict(o) for o in self.officer_rows.values() if o["username"] == username), None)

    def officer_by_id(self, officer_id):
        row = self.officer_rows.get(officer_id)
        return dict(row) if row else None

    def admin_count(self):
        return sum(1 for o in self.officer_rows.values() if o["is_admin"] and not o["disabled"])

    def add_officer(self, username, password_hash, is_admin=False):
        self._seq += 1
        row = {"id": self._seq, "username": username, "password_hash": password_hash, "is_admin": is_admin,
               "must_change_password": True, "disabled": False, "failed_attempts": 0, "locked_until": None,
               "created_at": datetime.now(timezone.utc), "signed_in_at": None}
        self.officer_rows[self._seq] = row
        return dict(row)

    def update_officer(self, officer_id, **fields):
        self.officer_rows[officer_id].update(fields)

    def open_session(self, token_hash, officer_id, client):
        now = datetime.now(timezone.utc)
        self.session_rows[token_hash] = {"token_hash": token_hash, "officer_id": officer_id, "created_at": now,
                                         "seen_at": now, "expires_at": now + timedelta(days=store.SESSION_DAYS),
                                         "client": client[:200]}

    def find_session(self, token_hash):
        now = datetime.now(timezone.utc)
        sess = self.session_rows.get(token_hash)
        if not sess or sess["expires_at"] <= now:
            return None
        officer = self.officer_rows.get(sess["officer_id"])
        if not officer or officer["disabled"]:
            return None
        renewed = False
        if (now - sess["seen_at"]).total_seconds() > 3600:
            sess["expires_at"] = now + timedelta(days=store.SESSION_DAYS)
            sess["seen_at"] = now
            renewed = True
        return {"officer": dict(officer), "renewed": renewed}

    def end_session(self, token_hash):
        self.session_rows.pop(token_hash, None)

    def end_sessions(self, officer_id):
        ended = [t for t, s in self.session_rows.items() if s["officer_id"] == officer_id]
        for t in ended:
            del self.session_rows[t]
        return len(ended)


@pytest.fixture
def hosted(monkeypatch):
    fake = FakeHosted()
    for name in ("hosted", "list_guilds", "put_guild", "delete_guild", "drop_schema", "get_setting", "put_setting",
                 "delete_setting", "cache_get", "cache_put", "cache_sync_report", "officers_exist", "officers",
                 "officer_by_name", "officer_by_id", "admin_count", "add_officer", "update_officer",
                 "open_session", "find_session", "end_session", "end_sessions"):
        monkeypatch.setattr(store, name, getattr(fake, name))
    # Hosted, asking whether the visitor is signed in to Warcraft Logs takes the storage's lock.
    monkeypatch.setattr(store, "advisory_lock", lambda name: contextlib.nullcontext())
    monkeypatch.delenv("ACCESS_KEY", raising=False)
    monkeypatch.delenv("RR_GUILD", raising=False)
    guilds._cached, guilds._cached_at = [], 0.0
    try:
        yield fake
    finally:
        guilds._cached, guilds._cached_at = [], 0.0


def _client():
    return TestClient(app, base_url=HTTPS)


def _officer(fake, username, password="Raidleader1", *, is_admin=False, must_change=False, disabled=False):
    row = fake.add_officer(username, _hash(password), is_admin=is_admin)
    fake.update_officer(row["id"], must_change_password=must_change, disabled=disabled)
    return fake.officer_by_id(row["id"])


def _sign_in(client, username, password, **extra):
    return client.post("/auth/login", data={"username": username, "password": password, **extra},
                       follow_redirects=False)


HTML = {"Accept": "text/html"}


# --- No sign-in on the desktop app ----------------------------------------------------------------------------

def test_the_desktop_app_has_no_sign_in(registry):
    client = _client()
    for path in ("/auth/login", "/auth/setup", "/auth/password", "/officers"):
        got = client.get(path, follow_redirects=False)
        assert got.status_code == 302 and got.headers["location"] == "/dashboard"


def test_the_cookie_consent_dialog_is_offered_on_the_welcome_page(registry):
    registry.unlink()
    page = _client().get("/welcome")
    assert page.status_code == 200 and "cookie-consent.js" in page.text


# --- Before the first officer: the access key and the first admin ---------------------------------------------

def test_the_access_key_guards_setup_until_the_first_officer_exists(hosted, monkeypatch):
    monkeypatch.setenv("ACCESS_KEY", "let-me-in")
    client = _client()
    assert client.get("/auth/setup").status_code == 403
    assert client.get("/auth/setup?key=wrong").status_code == 403

    opened = client.get("/auth/setup?key=let-me-in")
    assert opened.status_code == 200 and "Create the first admin" in opened.text
    cookie = opened.headers["set-cookie"]
    assert cookie.startswith("rr_access=") and "HttpOnly" in cookie and "Secure" in cookie
    assert client.get("/auth/setup").status_code == 200          # the cookie now opens the site

    made = client.post("/auth/setup", data={"username": "boss", "password": "Raidleader1", "again": "Raidleader1"},
                       follow_redirects=False)
    assert made.status_code == 303 and made.headers["location"] == "/live/#/officers"
    assert hosted.officer_by_name("boss")["is_admin"] is True

    # Once an officer exists the access key opens nothing and is not asked for: the sign-in page is the gate.
    fresh = _client()
    assert fresh.get("/auth/setup", headers=HTML, follow_redirects=False).headers["location"] == (
        "/auth/login?next=/auth/setup")
    assert fresh.get("/auth/login").status_code == 200
    assert fresh.get("/dashboard", headers=HTML, follow_redirects=False).headers["location"].startswith("/auth/login")


def test_the_first_admin_signs_up_and_lands_on_the_officers_page(hosted):
    client = _client()
    assert client.get("/auth/login", follow_redirects=False).headers["location"] == "/auth/setup"

    for bad, words in (
        ({"username": "boss", "password": "short", "again": "short"}, "A password has 6 to 200 characters."),
        ({"username": "boss", "password": "Raidleader1", "again": "Raidleader2"}, "The two passwords differ."),
        ({"username": "x", "password": "Raidleader1", "again": "Raidleader1"}, "A username has 3 to 32 characters:"),
    ):
        refused = client.post("/auth/setup", data=bad, follow_redirects=False)
        assert refused.status_code == 400 and words in refused.text
    assert not hosted.officer_rows

    made = client.post("/auth/setup", data={"username": "Boss", "password": "Raidleader1", "again": "Raidleader1"},
                       follow_redirects=False)
    assert made.status_code == 303 and made.headers["location"] == "/live/#/officers"
    cookie = made.headers["set-cookie"]
    assert cookie.startswith("rr_officer=") and "HttpOnly" in cookie and "Secure" in cookie
    assert "SameSite=lax" in cookie and f"Max-Age={store.SESSION_DAYS * 86400}" in cookie
    admin = hosted.officer_by_name("boss")
    assert admin["is_admin"] and not admin["must_change_password"] and admin["signed_in_at"] is not None
    token = cookie.split(";", 1)[0].split("=", 1)[1]
    assert token not in hosted.session_rows                 # only the token's hash is stored
    assert officers.token_hash(token) in hosted.session_rows

    page = client.get("/officers")
    assert page.status_code == 200 and "boss" in page.text and "Admin" in page.text
    assert 'data-ui="signed-in-officer"' in page.text and "/auth/logout" in page.text
    assert "New temporary password" in page.text


# --- Signing in and out, and what an unauthenticated visitor gets ---------------------------------------------

def test_signing_in_and_out(hosted):
    _officer(hosted, "alice", is_admin=True)
    client = _client()
    assert client.get("/auth/login").status_code == 200

    wrong = _sign_in(client, "alice", "not-the-password")
    assert wrong.status_code == 401 and "4 tries left" in wrong.text
    assert hosted.officer_by_name("alice")["failed_attempts"] == 1
    unknown = _sign_in(client, "nobody", "whatever-long")
    assert unknown.status_code == 401 and "Wrong username or password." in unknown.text

    good = _sign_in(client, "alice", "Raidleader1", next="/bosses")
    assert good.status_code == 303 and good.headers["location"] == "/bosses"
    assert good.headers["set-cookie"].startswith("rr_officer=")
    assert hosted.officer_by_name("alice")["failed_attempts"] == 0
    assert hosted.officer_by_name("alice")["signed_in_at"] is not None

    # Signed in, the sign-in page sends them on (home: with no guild tracked here, the welcome page); the page
    # shows who is signed in.
    assert client.get("/auth/login", follow_redirects=False).headers["location"] == "/welcome"
    assert "alice" in client.get("/auth/password").text

    # Only a page of this site is a next page.
    other = _client()
    for bad_next in ("//evil.example", "https://evil.example", "/auth/login"):
        left = _sign_in(other, "alice", "Raidleader1", next=bad_next)
        assert left.status_code == 303 and left.headers["location"] == "/welcome"

    token_hash = officers.token_hash(client.cookies.get("rr_officer"))
    assert token_hash in hosted.session_rows
    out = client.post("/auth/logout", follow_redirects=False)
    assert out.status_code == 303 and out.headers["location"] == "/auth/login"
    assert "rr_officer=" in out.headers.get("set-cookie", "") and "Max-Age=0" in out.headers.get("set-cookie", "")
    assert token_hash not in hosted.session_rows
    landed = client.get("/auth/password", headers=HTML, follow_redirects=False)
    assert landed.status_code == 302 and landed.headers["location"] == "/auth/login?next=/auth/password"


def _track_a_guild(monkeypatch):
    """One guild tracked, as on the live site: then home is the application's front page, not the welcome page."""
    monkeypatch.setattr(store, "list_guilds", lambda: [{"id": "main", "name": "Test"}])
    guilds._cached, guilds._cached_at = [], 0.0


def test_the_angular_app_is_where_a_signed_in_officer_lands(hosted, monkeypatch):
    """Owner, 2026-12-24: the Angular app (/live/) is the hosted site's default interface. The sign-in, the first
    admin, a saved password and the return from the Warcraft Logs sign-in all lead there; the sign-in, setup and
    welcome pages stay server-rendered, as the way in."""
    from app.services import wcl_auth
    client, other = _client(), _client()
    # Nothing tracked yet: the welcome page is the way in, and adding the first guild opens the app, on its Ingest
    # page, where the guild's logs are picked (owner, 2026-12-24: nothing is imported by adding a guild).
    page = client.get("/welcome")
    assert page.status_code == 200 and "const front = '/live/'" in page.text and "'#/ingest'" in page.text
    _track_a_guild(monkeypatch)
    _officer(hosted, "alice", is_admin=True)

    # Signed out, the front page is the sign-in page: signing in from there comes back to it, which is the app;
    # signing in with no page asked for opens the app directly.
    assert client.get("/", headers=HTML, follow_redirects=False).headers["location"] == "/auth/login?next=/"
    assert _sign_in(client, "alice", "Raidleader1", next="/").headers["location"] == "/"
    assert 'name="next" value="/live/"' in other.get("/auth/login").text
    assert _sign_in(other, "alice", "Raidleader1").headers["location"] == "/live/"
    assert client.get("/", headers=HTML, follow_redirects=False).headers["location"] == "/live/"
    assert client.get("/auth/login", follow_redirects=False).headers["location"] == "/live/"
    assert client.get("/welcome", follow_redirects=False).headers["location"] == "/live/"

    # A page asked for still wins: a bookmark of a server-rendered page comes back there.
    assert _sign_in(_client(), "alice", "Raidleader1", next="/bosses").headers["location"] == "/bosses"

    # A saved password, and coming back from signing in to Warcraft Logs.
    saved = client.post("/auth/password", data={"current": "Raidleader1", "password": "Anotherpass1",
                                                "again": "Anotherpass1"}, follow_redirects=False)
    assert saved.status_code == 303 and saved.headers["location"] == "/live/"
    monkeypatch.setattr(wcl_auth, "new_state", lambda: "the-state")
    client.get("/auth/wcl/login", follow_redirects=False)
    with patch("app.routers.wcl.wcl_auth.exchange_code") as exchange:
        back = client.get("/auth/wcl/callback?code=x&state=the-state", follow_redirects=False)
    exchange.assert_called_once()
    assert back.status_code == 302 and back.headers["location"] == "/live/#/ingest?wcl=signed-in"


def test_a_visitor_who_is_not_signed_in_is_sent_to_the_sign_in_page_or_401(hosted):
    _officer(hosted, "alice", is_admin=True)
    client = _client()
    page = client.get("/dashboard", headers=HTML, follow_redirects=False)
    assert page.status_code == 302 and page.headers["location"] == "/auth/login?next=/dashboard"
    api = client.get("/api/context")
    assert api.status_code == 401 and api.json() == {"detail": "Sign in to Raid Review."}
    # Static files stay open; the watcher needs a sign-in like everything else.
    assert client.get("/static/theme.css").status_code == 200
    live = client.get("/live/", follow_redirects=False)
    assert live.status_code == 401
    # A wrong cookie is no sign-in.
    client.cookies.set("rr_officer", "made-up-token")
    assert client.get("/api/context").status_code == 401


def test_five_wrong_passwords_lock_the_account_for_fifteen_minutes(hosted):
    _officer(hosted, "bob")
    client = _client()
    for attempt in range(4):
        got = _sign_in(client, "bob", "wrong-password")
        assert got.status_code == 401 and f"{4 - attempt} tries left" in got.text
    fifth = _sign_in(client, "bob", "wrong-password")
    assert fifth.status_code == 401 and "Locked for 15 minutes." in fifth.text
    locked_until = hosted.officer_by_name("bob")["locked_until"]
    assert locked_until is not None and locked_until > datetime.now(timezone.utc)
    assert hosted.officer_by_name("bob")["failed_attempts"] == 0

    during = _sign_in(client, "bob", "Raidleader1")          # the right password doesn't open a locked account
    assert during.status_code == 401 and "Too many wrong passwords." in during.text
    assert not hosted.session_rows

    hosted.update_officer(1, locked_until=datetime.now(timezone.utc) - timedelta(seconds=1))
    after = _sign_in(client, "bob", "Raidleader1")
    assert after.status_code == 303 and after.headers["location"] == "/welcome"
    assert hosted.officer_by_name("bob")["locked_until"] is None


# --- Temporary passwords and changing passwords ---------------------------------------------------------------

def test_a_temporary_password_must_be_changed_before_anything_else(hosted):
    _officer(hosted, "newbie", "Temporarypw1", must_change=True)
    client = _client()
    got = _sign_in(client, "newbie", "Temporarypw1")
    assert got.status_code == 303 and got.headers["location"] == "/auth/password"
    assert client.get("/dashboard", headers=HTML, follow_redirects=False).headers["location"] == "/auth/password"
    api = client.get("/api/context")
    assert api.status_code == 403 and api.json() == {"detail": "Change your password first."}
    form = client.get("/auth/password")
    assert form.status_code == 200 and "temporary password" in form.text

    for data, words in (
        ({"password": "Newpassword1", "again": "Newpassword2"}, "The two new passwords differ."),
        ({"password": "short", "again": "short"}, "A password has 6 to 200 characters."),
    ):
        refused = client.post("/auth/password", data=data, follow_redirects=False)
        assert refused.status_code == 400 and words in refused.text
    assert hosted.officer_by_name("newbie")["must_change_password"] is True

    saved = client.post("/auth/password", data={"current": "ignored", "password": "Newpassword1",
                                                "again": "Newpassword1"}, follow_redirects=False)
    assert saved.status_code == 303 and saved.headers["location"] == "/welcome"
    row = hosted.officer_by_name("newbie")
    assert row["must_change_password"] is False and officers.check_password("Newpassword1", row["password_hash"])

    fresh = _client()
    assert _sign_in(fresh, "newbie", "Temporarypw1").status_code == 401
    assert _sign_in(fresh, "newbie", "Newpassword1").headers["location"] == "/welcome"


def test_changing_a_password_later_needs_the_current_one(hosted):
    _officer(hosted, "carol")
    client = _client()
    assert _sign_in(client, "carol", "Raidleader1").status_code == 303
    page = client.get("/auth/password")
    assert page.status_code == 200 and "Current password" in page.text and "Back to the dashboard" in page.text
    wrong = client.post("/auth/password", data={"current": "not-it-at-all", "password": "Anotherpass1",
                                                "again": "Anotherpass1"}, follow_redirects=False)
    assert wrong.status_code == 400 and "The current password is wrong." in wrong.text
    saved = client.post("/auth/password", data={"current": "Raidleader1", "password": "Anotherpass1",
                                                "again": "Anotherpass1"}, follow_redirects=False)
    assert saved.status_code == 303 and saved.headers["location"] == "/welcome"
    assert officers.check_password("Anotherpass1", hosted.officer_by_name("carol")["password_hash"])


# --- Admins manage the officers -------------------------------------------------------------------------------

def test_admins_add_officers_who_then_sign_in_with_the_temporary_password(hosted):
    _officer(hosted, "alice", is_admin=True)
    admin = _client()
    assert _sign_in(admin, "alice", "Raidleader1").status_code == 303

    added = admin.post("/officers/add", data={"username": "Bob"}, follow_redirects=False)
    assert added.status_code == 303 and added.headers["location"] == "/officers"
    page = admin.get("/officers")
    assert page.status_code == 200 and "bob can sign in with the temporary password" in page.text
    (temporary,) = _TEMP.findall(page.text)
    assert "It is not shown again" in page.text
    assert temporary not in admin.get("/officers").text           # the notice shows once
    bob = hosted.officer_by_name("bob")
    assert bob["is_admin"] is False and bob["must_change_password"] is True
    assert officers.check_password(temporary, bob["password_hash"])

    newcomer = _client()
    first = _sign_in(newcomer, "bob", temporary)
    assert first.status_code == 303 and first.headers["location"] == "/auth/password"

    duplicate = admin.post("/officers/add", data={"username": "BOB"}, follow_redirects=True)
    assert "Not added: There is an officer with that username already." in duplicate.text
    bad = admin.post("/officers/add", data={"username": "a"}, follow_redirects=True)
    assert "Not added: A username has 3 to 32 characters" in bad.text


def test_only_admins_can_open_the_combat_log_watcher(hosted, monkeypatch):
    _officer(hosted, "alice", is_admin=True)
    _officer(hosted, "bob")
    admin = _client()
    assert _sign_in(admin, "alice", "Raidleader1").status_code == 303
    assert admin.get("/live/", follow_redirects=False).status_code in (200, 404)   # built files may be absent

    officer = _client()
    assert _sign_in(officer, "bob", "Raidleader1").status_code == 303
    assert officer.get("/live/", follow_redirects=False).status_code in (200, 404)   # the Angular app loads
    blocked = officer.post("/wcl/live/pull-ended", json={"difficulty": 5, "name": "Boss", "kill": False})
    assert blocked.status_code == 403
    assert blocked.json() == {"detail": "Only an admin can use the combat-log watcher."}
    # The rule tester's answers are for admins too (its page is the app's /rule-tester).
    tester = officer.get("/api/rule-tester/report", params={"q": "1W7NrTznVb2CF9Dm"})
    assert tester.status_code == 403
    assert tester.json() == {"detail": "Only an admin can use the rule tester."}

    # The sidebar link is for admins only; the officers page is the admin-only page that extends base.html.
    monkeypatch.setattr(store, "list_guilds", lambda: [{"id": "main", "name": "Test"}])
    monkeypatch.setattr(difficulty, "nav",
                        lambda db=None: {"current": 5, "name": "Mythic", "options": []})
    guilds._cached, guilds._cached_at = [], 0.0
    assert 'data-ui="watcher-link"' in admin.get("/officers").text
    # Opening the watcher's address as a page sends an officer who isn't an admin to the app.
    assert officer.get("/wcl/live/pull-ended", headers=HTML, follow_redirects=False).headers["location"] == "/live/"
    # ... and so does the rule tester's address.
    assert officer.get("/api/rule-tester/report", headers=HTML,
                       follow_redirects=False).headers["location"] == "/live/"
    assert 'data-ui="watcher-link"' not in officer.get("/auth/password").text


def test_only_admins_manage_officers(hosted):
    _officer(hosted, "alice", is_admin=True)
    charlie = _officer(hosted, "charlie")
    client = _client()
    assert _sign_in(client, "charlie", "Raidleader1").status_code == 303
    assert client.get("/officers").status_code == 403
    refused = client.post("/officers/add", data={"username": "dave"})
    assert refused.status_code == 403 and "Only an admin" in refused.text
    assert hosted.officer_by_name("dave") is None
    assert "officers" not in client.get("/auth/password").text   # no admin link in the sidebar


def test_admins_manage_officers_through_the_json_api(hosted):
    _officer(hosted, "alice", is_admin=True)
    admin = _client()
    assert _sign_in(admin, "alice", "Raidleader1").status_code == 303

    listed = admin.get("/api/officers")
    assert listed.status_code == 200
    assert listed.json()["me"] == {"id": 1, "username": "alice"}
    assert [o["username"] for o in listed.json()["officers"]] == ["alice"]
    assert "password_hash" not in listed.json()["officers"][0]      # never sent to the browser

    added = admin.post("/api/officers/add", json={"username": "Bob"})
    assert added.status_code == 200
    temporary = added.json()["temporary"]
    assert re.fullmatch(r"[A-Z][2-9][a-z2-9]{14}", temporary)
    bob = hosted.officer_by_name("bob")
    assert officers.check_password(temporary, bob["password_hash"])

    reset = admin.post(f"/api/officers/{bob['id']}/password")
    assert reset.status_code == 200 and reset.json()["temporary"] != temporary
    assert hosted.officer_by_name("bob")["must_change_password"] is True

    made_admin = admin.post(f"/api/officers/{bob['id']}/admin")
    assert made_admin.status_code == 200 and hosted.officer_by_name("bob")["is_admin"] is True
    disabled = admin.post(f"/api/officers/{bob['id']}/disabled")
    assert disabled.status_code == 200 and hosted.officer_by_name("bob")["disabled"] is True

    _officer(hosted, "charlie")
    outsider = _client()
    assert _sign_in(outsider, "charlie", "Raidleader1").status_code == 303
    assert outsider.get("/api/officers").status_code == 403
    assert outsider.post("/api/officers/add", json={"username": "dave"}).status_code == 403
    assert hosted.officer_by_name("dave") is None


def test_an_admin_resets_a_password_ends_sign_ins_enables_disables_and_shares_or_keeps_admin(hosted):
    alice = _officer(hosted, "alice", is_admin=True)
    bob = _officer(hosted, "bob")
    admin = _client()
    assert _sign_in(admin, "alice", "Raidleader1").status_code == 303
    bob_client = _client()
    assert _sign_in(bob_client, "bob", "Raidleader1").status_code == 303
    assert admin.get("/officers").text.count("End sign-ins") >= 1

    # A new temporary password ends their sign-ins and must be changed at the next sign-in.
    reset = admin.post(f"/officers/{bob['id']}/password", follow_redirects=True)
    assert f"bob has a new temporary password" in reset.text
    (temporary,) = _TEMP.findall(reset.text)
    assert hosted.officer_by_name("bob")["must_change_password"] is True
    assert bob_client.get("/auth/password", headers=HTML, follow_redirects=False).status_code == 302
    assert _sign_in(_client(), "bob", "Raidleader1").status_code == 401
    again = _client()
    first = _sign_in(again, "bob", temporary)
    assert first.status_code == 303 and first.headers["location"] == "/auth/password"

    # End sign-ins: they have to sign in again.
    hosted.update_officer(bob["id"], must_change_password=False)
    ended = admin.post(f"/officers/{bob['id']}/sessions", follow_redirects=True)
    assert "1 sign-in(s) of bob were ended." in ended.text
    assert again.get("/auth/password", headers=HTML, follow_redirects=False).status_code == 302

    # Disabling blocks signing in and ends the sign-ins there were; enabling lets them back in.
    again = _client()
    assert _sign_in(again, "bob", temporary).status_code == 303
    off = admin.post(f"/officers/{bob['id']}/disabled", follow_redirects=True)
    assert "bob was disabled; their sign-ins were ended" in off.text
    assert hosted.officer_by_name("bob")["disabled"] is True
    assert again.get("/auth/password", headers=HTML, follow_redirects=False).status_code == 302
    assert _sign_in(_client(), "bob", temporary).status_code == 401
    on = admin.post(f"/officers/{bob['id']}/disabled", follow_redirects=True)
    assert "bob can sign in again" in on.text
    assert _sign_in(_client(), "bob", temporary).status_code == 303

    # Admins: make bob an admin, then both can manage; the last admin can't be demoted or disabled, and nobody
    # can disable themselves.
    assert admin.post(f"/officers/{bob['id']}/admin", follow_redirects=True).text.count("bob is now an admin") == 1
    assert hosted.officer_by_name("bob")["is_admin"] is True
    assert unescape(admin.post(f"/officers/{alice['id']}/disabled", follow_redirects=True).text).count(
        "you can't disable yourself") == 1
    assert hosted.officer_by_name("alice")["is_admin"] is True
    assert admin.post(f"/officers/{bob['id']}/admin", follow_redirects=True).text.count("bob is no longer an admin") == 1
    last = admin.post(f"/officers/{alice['id']}/admin", follow_redirects=True)
    assert "Not changed: someone has to be the admin." in last.text
    assert hosted.officer_by_name("alice")["is_admin"] is True
    for path in (f"/officers/999/password", f"/officers/999/admin", f"/officers/999/disabled",
                 f"/officers/999/sessions"):
        assert admin.post(path).status_code == 404


# --- Sessions last 30 days, start over when the officer comes back, and end when they should -----------------

def test_a_sign_in_lasts_thirty_days_and_starts_over_on_return(hosted):
    _officer(hosted, "dave")
    client = _client()
    assert _sign_in(client, "dave", "Raidleader1").status_code == 303
    (sess,) = hosted.session_rows.values()
    now = datetime.now(timezone.utc)
    assert timedelta(days=29, hours=23) < sess["expires_at"] - now <= timedelta(days=30)

    sess["seen_at"] = now - timedelta(minutes=10)            # back soon: nothing changes
    before = sess["expires_at"]
    assert "rr_officer=" not in client.get("/auth/password").headers.get("set-cookie", "")
    assert sess["expires_at"] == before

    sess["seen_at"] = now - timedelta(hours=2)               # back after a while: extended
    renewed = client.get("/auth/password")
    assert renewed.status_code == 200
    assert renewed.headers["set-cookie"].startswith("rr_officer=")
    assert sess["expires_at"] > before


def test_an_expired_session_and_a_disabled_officer_are_signed_out(hosted):
    dave = _officer(hosted, "dave")
    client = _client()
    assert _sign_in(client, "dave", "Raidleader1").status_code == 303
    (sess,) = hosted.session_rows.values()
    sess["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)
    assert client.get("/api/context").status_code == 401

    client = _client()
    assert _sign_in(client, "dave", "Raidleader1").status_code == 303
    hosted.update_officer(dave["id"], disabled=True)
    assert client.get("/api/context").status_code == 401
