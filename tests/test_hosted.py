"""A hosted deployment (app/store.py): the tracked guilds are rows of a database, each guild's tables are a
schema named after it, and the shown guild belongs to the visitor's request only.

The storage functions are faked here, so these run everywhere without a database. The real PostgreSQL is
exercised by tests/test_hosted_postgres.py when RAIDREVIEW_TEST_DATABASE_URL is set.
"""
import contextlib
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app import database, guilds, store
from app.database import get_db
from app.main import app
from app.routers import system, wcl as wcl_router
from app.services import wcl, wcl_auth
from app.services import wcl as wcl_module
from app.services.wcl_cache import WCLCache, for_session


class FakeStore:
    """What its callers need from the storage, in memory."""

    def __init__(self):
        self.rows: dict[str, dict] = {}
        self.order: list[str] = []
        self.settings: dict[str, object] = {}
        self.cache: dict[tuple[str, str], tuple[str, dict]] = {}
        self.dropped: list[str] = []

    def hosted(self):
        return True

    def list_guilds(self):
        return [dict(self.rows[i]) for i in self.order]

    def put_guild(self, data):
        if data["id"] not in self.rows:
            self.order.append(data["id"])
        self.rows[data["id"]] = {k: data.get(k) for k in store.GUILD_FIELDS}

    def delete_guild(self, guild_id):
        self.rows.pop(guild_id, None)
        self.order = [i for i in self.order if i != guild_id]

    def get_setting(self, key):
        return self.settings.get(key)

    def put_setting(self, key, value):
        self.settings[key] = value

    def delete_setting(self, key):
        self.settings.pop(key, None)

    def cache_get(self, guild_id, key):
        return self.cache.get((guild_id, key), (None, None))[1]

    def cache_put(self, guild_id, report_code, key, data):
        self.cache[(guild_id, key)] = (report_code, data)

    def cache_sync_report(self, guild_id, report_code, end_time):
        for saved in [k for k, (code, _) in self.cache.items() if k[0] == guild_id and code == report_code]:
            del self.cache[saved]

    def drop_schema(self, guild_id):
        self.dropped.append(guild_id)


@pytest.fixture
def fake_store(monkeypatch):
    fake = FakeStore()
    for name in ("hosted", "list_guilds", "put_guild", "delete_guild", "get_setting", "put_setting",
                 "delete_setting", "cache_get", "cache_put", "cache_sync_report", "drop_schema"):
        monkeypatch.setattr(store, name, getattr(fake, name))
    monkeypatch.setattr(store, "advisory_lock", lambda name: contextlib.nullcontext())
    monkeypatch.delenv("RR_GUILD", raising=False)
    guilds._cached_at = 0.0
    token = guilds.use_guild(None)
    yield fake
    guilds.forget_guild(token)
    guilds._cached_at = 0.0


def test_a_guilds_schema_is_named_after_it_and_refuses_anything_else():
    assert store.schema_for("skitsamma") == "guild_skitsamma"
    assert store.schema_for("some-guild-2") == "guild_some_guild_2"
    for bad in ("Skitsamma", "a_b", "a b", "a/b", "..", "", "a-", "-a", "drop table x"):
        with pytest.raises(ValueError):
            store.schema_for(bad)
    # A long id gets a hashed name that still fits PostgreSQL's limit, and stays recognisable in this process.
    long_id = "a" * 80
    assert len(store.schema_for(long_id)) <= 63 and store.schema_for(long_id) != store.schema_for("b" * 80)
    with pytest.raises(RuntimeError):
        store.guild_of(create_engine("sqlite://"))   # an engine that was never pointed at a guild


def test_the_registry_comes_from_the_store_in_the_order_guilds_were_added(fake_store):
    alpha = guilds.add("Alpha", server="Ravencrest", server_slug="ravencrest", region="eu", wcl_id=1)
    beta = guilds.add("Beta", server="Ravencrest", server_slug="ravencrest", region="eu", wcl_id=2)
    assert [g.id for g in guilds.all_guilds()] == [alpha.id, beta.id] == fake_store.order
    assert fake_store.rows["alpha"]["server"] == "Ravencrest" and fake_store.rows["alpha"]["wcl_id"] == 1
    assert guilds.find(wcl_id=2).id == "beta"
    guilds.update(alpha.id, label="A-team")
    assert guilds.label(alpha.id) == "A-team" and fake_store.rows["alpha"]["label"] == "A-team"
    guilds.remove(beta.id)
    assert [g.id for g in guilds.all_guilds()] == ["alpha"] and "beta" not in fake_store.rows


def test_without_a_visitors_choice_the_first_guild_is_shown_and_a_choice_lasts_one_request(fake_store):
    guilds.add("Alpha")
    guilds.add("Beta")
    assert guilds.current_id() == "alpha"
    token = guilds.use_guild("beta")
    assert guilds.current_id() == "beta" and guilds.current().name == "Beta"
    guilds.forget_guild(token)
    assert guilds.current_id() == "alpha"
    token = guilds.use_guild("deleted-guild")      # a choice that no longer exists falls back
    assert guilds.current_id() == "alpha"
    guilds.forget_guild(token)


def test_selecting_a_guild_is_this_visitors_choice_not_everyones(fake_store):
    guilds.add("Alpha")
    guilds.add("Beta")
    mine = TestClient(app)
    assert mine.post("/guilds/select", json={"id": "beta"}).json() == {"ok": True}
    assert mine.post("/guilds/label", json={"label": "Theirs"}).json() == {"label": "Theirs"}
    assert fake_store.rows["beta"]["label"] == "Theirs" and fake_store.rows["alpha"]["label"] == ""
    other = TestClient(app)                        # another visitor: a browser without that session
    other.post("/guilds/label", json={"label": "Mine"})
    assert fake_store.rows["alpha"]["label"] == "Mine" and fake_store.rows["beta"]["label"] == "Theirs"
    assert mine.post("/guilds/select", json={"id": "nope"}).status_code == 404


def test_deleting_a_guild_drops_its_tables(fake_store):
    guilds.add("Alpha")
    guilds.add("Beta")
    assert TestClient(app).post("/guilds/beta/delete").status_code == 200
    assert fake_store.dropped == ["beta"] and [g.id for g in guilds.all_guilds()] == ["alpha"]


def test_the_welcome_page_offers_the_sign_in_the_first_guild_needs(fake_store):
    """A log that is unlisted or private on Warcraft Logs is read as the signed-in user. With no guild yet
    there is no Ingest dropdown, so the welcome page has to offer the sign-in itself."""
    client = TestClient(app)
    page = client.get("/welcome")
    assert page.status_code == 200 and "/auth/wcl/login" in page.text and "kept on this site" in page.text
    fake_store.settings["wcl_user_token"] = {"access_token": "t", "refresh_token": None, "expires_at": None}
    page = client.get("/welcome")
    assert page.status_code == 200 and "/auth/wcl/login" not in page.text and "welcome-signed-in" in page.text


def test_the_sign_in_token_is_kept_in_the_store_and_refreshed_there(fake_store, monkeypatch):
    wcl_auth._save({"access_token": "first", "refresh_token": "r1", "expires_in": 3600})
    assert fake_store.settings["wcl_user_token"]["access_token"] == "first"
    assert wcl_auth.get_user_token() == "first"    # not expired: no request to Warcraft Logs
    fake_store.settings["wcl_user_token"]["expires_at"] = "2000-01-01T00:00:00"
    monkeypatch.setattr(wcl_auth, "_request_token",
                        lambda data: {"access_token": "second", "refresh_token": "r2", "expires_in": 3600})
    assert wcl_auth.get_user_token() == "second" and fake_store.settings["wcl_user_token"]["refresh_token"] == "r2"
    wcl_auth.sign_out()
    assert "wcl_user_token" not in fake_store.settings and wcl_auth.get_user_token() is None


def test_a_guilds_sessions_start_each_transaction_inside_the_guilds_schema():
    """Every transaction of a guild's session begins with SET LOCAL search_path to the guild's schema (raw SQL
    with a bare table name means its tables). What that does is checked on a real PostgreSQL
    (tests/test_hosted_postgres.py); this makes sure SQLAlchemy calls the hook at all: written as a method on
    the Session subclass, it was silently ignored. SQLite rejects the statement, and the error shows it."""
    maker = database._guild_sessionmaker(create_engine("sqlite://"), "guild_alpha")
    with pytest.raises(OperationalError) as rejected:
        maker().execute(text("SELECT 1"))
    assert 'SET LOCAL search_path TO "guild_alpha"' in str(rejected.value)


class FakeDatabase:
    """What the health check asks of a session on the storage (app/routers/system.py)."""

    def __init__(self):
        self.statements = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, statement):
        sql = str(statement)
        self.statements.append(sql)
        answer = "PostgreSQL 17.4, on x86_64" if "version()" in sql else "neondb"
        return type("Answer", (), {"scalar": lambda self: answer})()


def test_the_health_check_reports_the_storage(fake_store, monkeypatch):
    monkeypatch.setenv("CRON_SECRET", "test-secret")
    monkeypatch.setattr(store, "session", FakeDatabase)
    client = TestClient(app)
    token = {"Authorization": "Bearer test-secret"}
    assert client.get("/api/system/db-check").status_code == 401                      # the token is required
    assert client.get("/api/system/db-check", headers={"Authorization": "Bearer nope"}).status_code == 401
    report = client.get("/api/system/db-check", headers=token)
    assert report.status_code == 200
    body = report.json()
    assert body["ok"] is True and body["server"] == "PostgreSQL 17.4" and body["database"] == "neondb"
    assert body["storage"] == {
        "tables": ["app_files", "app_guilds", "app_jobs", "app_officer_sessions", "app_officers",
                   "app_settings", "app_wcl_cache", "app_wcl_reports"],
        "guilds": [],
        "guildsNeedingMigration": [],
    }


def _job(code="abc", status="queued", **more):
    return {"code": code, "title": code.upper(), "status": status, "message": "", "update": False, "live": False,
            "new_pulls": 0, "guild": "alpha", "quiet_empty": False, **more}


def test_the_page_waiting_for_imports_has_its_request_do_the_work(fake_store, monkeypatch):
    """Hosted, imports happen inside requests (app/services/import_queue.py): the page asks /wcl/import/run,
    which works on the queue and answers like the status; the status itself only reads."""
    calls = []
    _JOBS = [_job()]

    class Queue:
        def run_for(self, seconds):
            calls.append(seconds)
            return self.jobs()

        def jobs(self, guild=None):
            return [j for j in _JOBS if guild is None or j["guild"] == guild]

        def active(self, guild=None):
            return any(j["status"] in ("queued", "running") for j in self.jobs(guild))

    guilds.add("Alpha")
    token = guilds.use_guild("alpha")
    try:
        monkeypatch.setattr(wcl_router, "import_queue", Queue())
        client = TestClient(app)
        assert client.get("/wcl/import/status").json() == {"active": True, "jobs": _JOBS, "waitingForWcl": None}
        assert calls == []                                               # the status never works
        answer = client.post("/wcl/import/run").json()
        assert calls == [wcl_router.RUN_SECONDS] and answer == {
            "active": True, "jobs": _JOBS, "waitingForWcl": None, "importedPulls": 0}
        _JOBS[0]["status"] = "done"
        assert client.post("/wcl/import/run").json() == {
            "active": False, "jobs": _JOBS, "waitingForWcl": None, "importedPulls": 0}
    finally:
        guilds.forget_guild(token)


def test_the_minute_trigger_does_the_hosted_work(fake_store, monkeypatch):
    """A hosted deployment has no threads: the trigger advances the import queue for a short while and checks
    the guilds whose auto-import turn it is (app/routers/system.py)."""
    monkeypatch.setenv("CRON_SECRET", "test-secret")
    guilds.add("Alpha")
    guilds.add("Beta")
    calls = []
    jobs = [_job("a", "queued"), _job("b", "running"), _job("c", "done"), _job("d", "failed")]
    queue = SimpleNamespace(run_for=lambda seconds: calls.append(("work", seconds)) or jobs)
    importer = SimpleNamespace(check_due=lambda g: calls.append(("check", g)) or g == "beta")
    live = SimpleNamespace(check_due=lambda: calls.append(("live", None)) or ["alpha"])
    monkeypatch.setattr(system, "import_queue", queue)
    monkeypatch.setattr(system, "auto_importer", importer)
    monkeypatch.setattr(system, "live_imports", live)
    answer = TestClient(app).get("/api/system/tick", headers={"Authorization": "Bearer test-secret"}).json()
    assert answer["ok"] is True
    assert answer["hosted"] == {"liveChecked": ["alpha"], "queue": {"waiting": 1, "running": 1, "done": 1, "failed": 1},
                                "autoImportChecked": ["beta"]}
    assert calls == [("live", None), ("work", system.TICK_WORK_S), ("check", "alpha"), ("check", "beta")]   # tonight's log first


def test_the_minute_trigger_leaves_the_desktop_app_to_its_threads(monkeypatch):
    monkeypatch.setenv("CRON_SECRET", "test-secret")
    def never(*args):
        raise AssertionError("a request did work on the desktop app")
    monkeypatch.setattr(system, "import_queue", SimpleNamespace(run_for=never))
    monkeypatch.setattr(system, "auto_importer", SimpleNamespace(check_due=never))
    monkeypatch.setattr(system, "live_imports", SimpleNamespace(check_due=never))
    answer = TestClient(app).get("/api/system/tick", headers={"Authorization": "Bearer test-secret"}).json()
    assert answer["ok"] is True and answer["hosted"] is None


def _wcl_answers(first_is_a_long_wait: bool):
    """A Warcraft Logs that answers the first request with 'wait 47 minutes' (or not), then normally."""
    asked = []

    def answer(url, **kwargs):
        asked.append(url)
        request = httpx.Request("POST", url)
        if first_is_a_long_wait and len(asked) == 1:
            return httpx.Response(429, headers={"Retry-After": "2826"}, request=request)
        return httpx.Response(200, json={"data": {"user": {"id": 7}}}, request=request)

    return answer, asked


def test_a_long_wait_asked_by_warcraft_logs_is_kept_not_sat_out_in_a_request(fake_store, monkeypatch):
    """Hosted, a request may only run so long and the platform ends it there. So when Warcraft Logs answers
    429 with a Retry-After of many minutes, the client doesn't sleep through that: it says when requests are
    allowed again (WCLRateLimited), remembers that where every server sees it, and asks nothing before then."""
    answer, asked = _wcl_answers(first_is_a_long_wait=True)
    monkeypatch.setattr(wcl_module.httpx, "post", answer)
    monkeypatch.setattr(wcl_module.time, "sleep", lambda seconds: pytest.fail(f"slept {seconds:.0f} s in a request"))
    clock = 1_800_000_000.0
    monkeypatch.setattr(wcl_module, "_now", lambda: clock)
    client = wcl.WCLClient("id", "secret", user_token="tok")
    with pytest.raises(wcl.WCLRateLimited) as waiting:
        client.query("{ user { id } }")
    assert waiting.value.until == clock + 2826 and "allows requests again at" in str(waiting.value)
    assert fake_store.settings[wcl_module.WCL_WAIT_KEY] == clock + 2826
    with pytest.raises(wcl.WCLRateLimited):     # before that time: no request, the same answer at once
        client.query("{ user { id } }")
    assert len(asked) == 1
    clock += 2827
    assert client.query("{ user { id } }") == {"user": {"id": 7}} and len(asked) == 2


def test_on_the_desktop_app_the_client_waits_out_warcraft_logs(monkeypatch):
    """No request limit there: the client sleeps as long as Warcraft Logs asks, as it always did."""
    answer, asked = _wcl_answers(first_is_a_long_wait=True)
    slept = []
    monkeypatch.setattr(wcl_module.httpx, "post", answer)
    monkeypatch.setattr(wcl_module.time, "sleep", slept.append)
    assert wcl.WCLClient("id", "secret", user_token="tok").query("{ user { id } }") == {"user": {"id": 7}}
    assert slept == [2826.0] and len(asked) == 2


def test_the_pages_are_told_when_warcraft_logs_allows_requests_again(fake_store, monkeypatch):
    """The log list, the queue's status and adding a guild answer at once with that time."""
    guilds.add("Alpha")
    token = guilds.use_guild("alpha")
    until = datetime(2026, 12, 20, 10, 58, 54, tzinfo=timezone.utc)
    shown = until.isoformat(timespec="seconds")

    def refusing(*args):
        raise wcl.WCLRateLimited(until.timestamp())

    try:
        monkeypatch.setattr(wcl_router, "wcl_waiting_until", lambda: until)
        monkeypatch.setattr(wcl_router.wcl_auth, "get_user_token", lambda: "tok")
        monkeypatch.setattr(wcl_router, "guild_reports", refusing)
        monkeypatch.setattr("app.services.guild_logs.report_guild", refusing)
        app.dependency_overrides[database.get_db] = lambda: object()   # the log list asks for a session first
        client = TestClient(app)
        assert client.get("/wcl/reports").json() == {"signed_in": True, "reports": [], "waiting_for_wcl": shown}
        assert client.post("/wcl/import/run").json()["waitingForWcl"] == shown
        assert client.get("/wcl/import/status").json()["waitingForWcl"] == shown
        answer = client.post("/guilds/add", json={"url": "https://www.warcraftlogs.com/reports/abcdef1234567890"})
        assert answer.status_code == 429 and "allows requests again at" in answer.json()["detail"]
    finally:
        app.dependency_overrides.pop(database.get_db, None)
        guilds.forget_guild(token)


class _NoReport:
    """What a live check asks of a guild's session: whether the live log is imported (here it isn't)."""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def query(self, *args):
        return self

    def filter(self, *args):
        return self

    def first(self):
        return None


def test_live_mode_is_kept_in_the_store_and_moved_on_by_whoever_is_turn(fake_store, monkeypatch):
    """Hosted: no thread. The switch and the timing live in the storage, and each step (the minute trigger's
    or a page's poll's) takes over where the last server stopped."""
    import time as time_module
    from app.services import live_import as live_module
    from app.services.live_import import LiveImports

    guilds.add("Alpha")
    guilds.add("Beta")
    queued = []
    monkeypatch.setattr(live_module, "import_queue", SimpleNamespace(
        enqueue=lambda code, title="", update=False, live=False, guild=None: queued.append((code, update, live, guild))))
    monkeypatch.setattr(live_module.wcl_auth, "get_user_token", lambda: "tok")
    ended = int(time_module.time() * 1000) - 60_000            # a log still being written to
    monkeypatch.setattr("app.services.guild_logs.guild_reports", lambda token, gid: {
        "reports": [{"code": "LIVE1", "title": "Tonight", "endTime": ended}]})
    monkeypatch.setattr(live_module, "session_for", lambda guild: _NoReport())

    server = LiveImports()
    server.set_enabled("alpha", True)
    assert server._thread is None and server._tail is None      # nothing runs in the background
    assert fake_store.settings["live:alpha"]["enabled"] is True
    assert LiveImports().live_ids() == {"alpha"}                # another server's object: read from the store

    trigger = LiveImports()                                     # e.g. the minute trigger's
    assert trigger.check_due() == ["alpha"]                     # finds tonight's log, queues its import
    assert queued == [("LIVE1", False, True, "alpha")]
    assert trigger.check_due() == [] and len(queued) == 1       # not again within the minute
    fake_store.settings["live:alpha"]["next_check"] = 0.0       # the minute is up
    assert trigger.check_due() == ["alpha"] and len(queued) == 2

    page = LiveImports()                                        # a page's poll, on another server
    assert page.pull_ended({"name": "Boss", "kill": False}) == ["alpha"]   # a pull just ended somewhere
    status = page.status("alpha")
    assert status["enabled"] is True and status["code"] == "LIVE1" and status["last_check"]
    assert len(fake_store.settings["live:alpha"]["retry_at"]) == len(live_module.RETRY_AFTER_S)   # left for the next

    page.set_enabled("alpha", False)
    assert LiveImports().live_ids() == set() and fake_store.settings["live:alpha"]["enabled"] is False


def test_the_installed_app_reports_a_pull_that_just_ended(fake_store, monkeypatch):
    """The combat-log watcher's call: every guild in live mode looks for the pull seconds later."""
    from app.services import live_import as live_module
    guilds.add("Alpha")
    token = guilds.use_guild("alpha")
    ended = []
    monkeypatch.setattr(live_module, "live_imports", SimpleNamespace(
        pull_ended=lambda end: ended.append(end) or ["alpha"]))
    try:
        client = TestClient(app)
        answer = client.post("/wcl/live/pull-ended", json={"difficulty": 16, "name": "Boss", "kill": False}).json()
        assert answer["ok"] is True and answer["live"] == ["alpha"] and ended == [{"name": "Boss", "kill": False}]
        assert answer["retry_in"] == sorted(answer["retry_in"]) and 0 < answer["retry_in"][0]   # when to ask the queue
        not_raid = client.post("/wcl/live/pull-ended", json={"difficulty": 8, "name": "Boss"}).json()
        assert not_raid["ok"] is False and len(ended) == 1     # a Mythic dungeon pull: not a raid's
    finally:
        guilds.forget_guild(token)


def _improve_queue(db):
    """An analysis queue on the test database whose analysis only records what it was asked. Its sessions are
    its own, as in the app (it closes them), on the test's database."""
    from sqlalchemy.orm import sessionmaker
    from app.models import Raider
    from app.services.improve import ImproveQueue
    raider = Raider(name="Analysed")
    db.add(raider)
    db.commit()
    ran = []
    own = sessionmaker(bind=db.get_bind())
    queue = ImproveQueue(session_factory=lambda guild: own(),
                         analyse=lambda session, raider_id, boss, progress: ran.append(boss) or {"boss": boss})
    return raider, ran, queue


def test_an_improve_analysis_runs_in_the_request_that_asks_for_it(fake_store, db):
    """Hosted: nothing runs in the background, so asking for an analysis runs it in that request. One
    analysis runs at a time on all servers; one cut off with its request failed, and another goes ahead."""
    from datetime import datetime, timedelta
    from app.models import ImproveAnalysis
    from app.services.improve import LEASE_S
    raider, ran, queue = _improve_queue(db)

    row = queue.enqueue(db, raider.id, "Boss")
    assert row.status == "queued" and queue._worker is None            # queued, and no thread starts
    assert queue.run_if_free("alpha", raider.id, "Boss") is True
    db.expire_all()                                                     # it ran on a session of its own
    assert ran == ["Boss"] and row.status == "done" and row.result == '{"boss": "Boss"}'

    other = ImproveAnalysis(raider_id=raider.id, boss_name="Other", status="running", message="Halfway",
                            updated_at=datetime.utcnow())
    db.add(other)
    queue.enqueue(db, raider.id, "Second")
    assert queue.run_if_free("alpha", raider.id, "Second") is False     # another analysis is running somewhere
    assert ran == ["Boss"] and other.status == "running"
    other.updated_at = datetime.utcnow() - timedelta(seconds=LEASE_S + 1)   # its progress went silent: cut off
    db.commit()
    assert queue.run_if_free("alpha", raider.id, "Second") is True
    assert ran == ["Boss", "Second"] and other.status == "failed" and "Try again" in other.message


def test_the_improve_tab_runs_an_analysis_through_the_page(fake_store, db, monkeypatch):
    """Hosted: starting one is the request that runs it; a queued one that nothing blocks is started by the
    page when the tab asks for its state (the tab's script then starts it)."""
    from datetime import datetime, timedelta
    from app.models import ImproveAnalysis
    from app.routers import improve as improve_router
    from app.services.improve import LEASE_S
    raider, ran, queue = _improve_queue(db)
    guilds.add("Alpha")
    token = guilds.use_guild("alpha")
    monkeypatch.setattr(improve_router, "improve_queue", queue)
    app.dependency_overrides[get_db] = lambda: db
    try:
        tab = f"/raiders/{raider.id}/improve?boss=Boss"
        client = TestClient(app)
        assert client.get(tab).json() == {"status": "none"}
        started = client.post(f"/raiders/{raider.id}/improve", json={"boss": "Boss"}).json()
        assert started["status"] == "done" and "html" not in started and ran == ["Boss"]

        other = ImproveAnalysis(raider_id=raider.id, boss_name="Other", status="running", message="Halfway",
                                updated_at=datetime.utcnow())
        db.add(other)
        db.commit()
        queue.enqueue(db, raider.id, "Second")
        waiting = client.get(f"/raiders/{raider.id}/improve?boss=Second").json()
        assert waiting["status"] == "queued" and "start" not in waiting      # another analysis is running
        other.updated_at = datetime.utcnow() - timedelta(seconds=LEASE_S + 1)
        db.commit()
        state = client.get(f"/raiders/{raider.id}/improve?boss=Second").json()
        assert state["status"] == "queued" and state["start"] is True        # the page asks to start it
        assert client.get(f"/raiders/{raider.id}/improve?boss=Other").json()["status"] == "failed"
        assert ran == ["Boss"]                                                # a state request never runs one
    finally:
        app.dependency_overrides.pop(get_db, None)
        guilds.forget_guild(token)


def _session_for(guild_id: str) -> Session:
    engine = create_engine("sqlite://").execution_options(schema_translate_map={None: store.schema_for(guild_id)})
    return Session(bind=engine)


def test_a_hosted_cache_belongs_to_one_guild(fake_store):
    alpha = for_session(_session_for("alpha"))
    beta = WCLCache(Path("unused"), "beta")
    alpha.put("report-a", "key", {"v": 1})
    assert alpha.get("key") == {"v": 1}
    assert beta.get("key") is None                       # never another guild's responses
    alpha.sync_report("report-a", 2)                     # the report changed: its responses are dropped
    assert alpha.get("key") is None
    with pytest.raises(ValueError):
        WCLCache(Path("unused"))                         # hosted: a cache must say whose it is
