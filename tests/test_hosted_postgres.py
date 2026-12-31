"""The hosted storage on a real PostgreSQL.

Skipped unless RAIDREVIEW_TEST_DATABASE_URL is set. It must point at a throwaway database whose name says
"test": these tests empty the queue's table for their guilds and run whatever is queued, so on the live
database they would wipe the real queue (that happened once, on 2026-12-20; the fixture now refuses any
database not named like a test one):

    RAIDREVIEW_TEST_DATABASE_URL=postgres://user:secret@host/raidreview_test uv run pytest tests/test_hosted_postgres.py -v

It touches only what it names itself (guilds "zz-test-*", their schemas, a token row and a file of the same
name) and removes all of it again, along with anything an interrupted earlier run left behind.
"""
import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy import delete, select, text, update
from sqlalchemy.engine import make_url

from app import database, guilds, store
from app.db_setup import is_current, prepare_guild
from app.models import Raider, TrackedAbility
from app.services import wcl_auth
from app.services.import_queue import HostedImportQueue
from app.services.wcl_cache import for_session

pytestmark = pytest.mark.skipif(not os.environ.get("RAIDREVIEW_TEST_DATABASE_URL"),
                                reason="needs RAIDREVIEW_TEST_DATABASE_URL (a throwaway PostgreSQL)")

PREFIX = "zz-test-"


def _leftovers():
    return [g.id for g in guilds.all_guilds() if g.id.startswith(PREFIX)]


def _remove(guild_ids):
    for guild_id in guild_ids:
        store.drop_schema(guild_id)
        guilds.remove(guild_id)
    with store.session() as db:       # their queued imports, if a run was interrupted
        db.execute(delete(store.jobs_table).where(store.jobs_table.c.guild_id.startswith(PREFIX)))
        db.commit()
    database._makers.clear()


@pytest.fixture(scope="module")
def hosted():
    database = make_url(os.environ["RAIDREVIEW_TEST_DATABASE_URL"]).database or ""
    if "test" not in database.lower():
        pytest.fail(f"{database!r} isn't named like a test database: these tests empty its queue table.")
    store.use_database(os.environ["RAIDREVIEW_TEST_DATABASE_URL"])
    store.create_all()
    _remove(_leftovers())
    yield store
    _remove(_leftovers())
    store.use_database(None)


def test_a_new_guild_gets_its_own_schema_migrated_to_the_latest_version(hosted):
    alpha = guilds.add("ZZ Test Alpha", server="Testing", server_slug="testing", region="eu", wcl_id=990001)
    beta = guilds.add("ZZ Test Beta", server="Testing", server_slug="testing", region="eu", wcl_id=990002)
    assert [alpha.id, beta.id] == ["zz-test-alpha", "zz-test-beta"]
    assert [g.id for g in guilds.all_guilds()][-2:] == [alpha.id, beta.id]   # stored, newest last
    assert not is_current(alpha.id)
    prepare_guild(alpha.id)
    prepare_guild(beta.id)
    assert is_current(alpha.id) and is_current(beta.id)
    with store.session() as db:
        schemas = [r[0] for r in db.execute(text("SELECT schema_name FROM information_schema.schemata"))]
    assert {"guild_zz_test_alpha", "guild_zz_test_beta"} <= set(schemas)


def test_one_guilds_rows_are_invisible_to_another(hosted):
    schema = store.schema_for("zz-test-alpha")
    with database.session_for("zz-test-alpha") as db:
        # Every transaction of a guild's session stands inside the guild's schema, where a bare table name
        # in raw SQL would mean its tables (a safety net: the app's queries name the schema themselves).
        assert db.execute(text("SHOW search_path")).scalar().replace('"', "") == schema
        db.commit()
        assert db.execute(text("SHOW search_path")).scalar().replace('"', "") == schema
        db.add(Raider(name="Alpha Raider"))
        db.commit()
        assert db.query(TrackedAbility).count() > 0       # prepare_guild seeds each guild's own list
        assert store.guild_of(db.get_bind()) == "zz-test-alpha"
    with database.session_for("zz-test-beta") as db:
        assert db.query(Raider).count() == 0
        assert db.query(TrackedAbility).count() > 0
        assert store.guild_of(db.get_bind()) == "zz-test-beta"


def test_cached_warcraft_logs_responses_are_kept_per_guild(hosted):
    with database.session_for("zz-test-alpha") as db:
        alpha = for_session(db)
    with database.session_for("zz-test-beta") as db:
        beta = for_session(db)
    alpha.put("abc", "key", {"answer": 42})
    assert alpha.get("key") == {"answer": 42}
    assert beta.get("key") is None
    alpha.sync_report("abc", 2)                         # the report changed: its responses go
    assert alpha.get("key") is None
    alpha.put("abc", "key", {"answer": 43})
    alpha.sync_report("abc", 2)                         # unchanged since: kept
    assert alpha.get("key") == {"answer": 43}


def test_the_sign_in_token_and_data_files_are_stored(hosted, monkeypatch):
    monkeypatch.setattr(wcl_auth, "TOKEN_KEY", "zz-test-token")   # never the real sign-in's row
    wcl_auth._save({"access_token": "token", "refresh_token": None, "expires_in": None})
    assert wcl_auth._read() == {"access_token": "token", "refresh_token": None, "expires_at": None}
    assert wcl_auth.get_user_token() == "token"        # through the advisory lock
    wcl_auth.sign_out()
    assert wcl_auth._read() is None
    store.write_file("zz-test.json", "{}")
    body, age = store.read_file("zz-test.json")
    assert body == "{}" and 0 <= age < 60
    store.delete_file("zz-test.json")
    assert store.read_file("zz-test.json") is None


def test_officers_and_their_sign_ins_are_stored(hosted):
    """The hosted officer accounts and their sign-ins, including the counts the officers page lists."""
    from app.services import officers
    name = "zz-test-officer"
    with store.session() as db:
        db.execute(delete(store.officer_sessions_table).where(
            store.officer_sessions_table.c.officer_id.in_(
                select(store.officers_table.c.id).where(store.officers_table.c.username == name))))
        db.execute(delete(store.officers_table).where(store.officers_table.c.username == name))
        db.commit()
    try:
        row = store.add_officer(name, officers.hash_password("Raidleader1"), is_admin=True)
        store.update_officer(row["id"], must_change_password=False)
        assert store.officer_by_name(name)["is_admin"] is True
        assert store.admin_count() >= 1
        token_hash = officers.token_hash("zz-test-token")
        store.open_session(token_hash, row["id"], "test")
        found = store.find_session(token_hash)
        assert found["officer"]["username"] == name and found["renewed"] is False
        mine = next(o for o in store.officers() if o["id"] == row["id"])
        assert mine["username"] == name and mine["sessions"] == 1 and mine["created_at"] is not None
        assert store.end_sessions(row["id"]) == 1
        assert store.find_session(token_hash) is None
        assert next(o for o in store.officers() if o["id"] == row["id"])["sessions"] == 0
    finally:
        with store.session() as db:
            db.execute(delete(store.officer_sessions_table).where(
                store.officer_sessions_table.c.officer_id.in_(
                    select(store.officers_table.c.id).where(store.officers_table.c.username == name))))
            db.execute(delete(store.officers_table).where(store.officers_table.c.username == name))
            db.commit()


def test_the_advisory_lock_holds_across_connections_and_ends_with_its_block(hosted):
    key = store.lock_key("zz-test-lock")

    def somebody_else_can_take_it() -> bool:
        with store.engine.connect() as other:
            taken = other.execute(text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": key}).scalar()
            other.rollback()
        return taken

    with store.advisory_lock("zz-test-lock"):
        assert somebody_else_can_take_it() is False
    assert somebody_else_can_take_it() is True          # the block finished: its commit let go of the lock
    with pytest.raises(RuntimeError):
        with store.advisory_lock("zz-test-lock"):
            raise RuntimeError("the work under the lock failed")
    assert somebody_else_can_take_it() is True          # the block failed: its rollback did


def test_migrating_leaves_nothing_behind_on_the_poolers_connections(hosted):
    """A migration stands inside a guild's schema for its own transaction only. The hosted database is reached
    through a pooler that hands its server connections on to every server of ours, so a search_path set for
    the session would stay with the connection and hide the storage tables from the next one to get it."""
    def fresh_search_path() -> str:
        with store.migration_engine().connect() as c:  # a new connection, as another server would get one
            return c.execute(text("SHOW search_path")).scalar()

    before = fresh_search_path()
    assert "guild_" not in before, before               # nothing from an earlier run is left behind
    prepare_guild("zz-test-alpha")                      # up to date already: the run is what is under test
    for _ in range(3):
        assert fresh_search_path() == before
    assert is_current("zz-test-alpha")


def test_a_guild_with_data_at_the_old_version_gets_the_difficulty_of_its_reference_groups(hosted):
    """Migration 020 as the hosted guild will meet it: its schema has rows, the Improve tab's reference groups
    lose their uniqueness over five columns and gain it over six, each old group marked Mythic."""
    from alembic import command
    from app.db_setup import _config
    gamma = guilds.add("ZZ Test Gamma", server="Testing", server_slug="testing", region="eu", wcl_id=990003)
    assert gamma.id == "zz-test-gamma"
    store.create_schema(gamma.id)
    cfg = _config()
    cfg.attributes["guild_schema"] = store.schema_for(gamma.id)
    command.upgrade(cfg, "019")                      # the version before Heroic and Mythic side by side
    with store.session() as db:
        db.execute(text('INSERT INTO "guild_zz_test_gamma"."improve_references" '
                        '(encounter_id, class_name, spec, metric, bracket, fetched_at, refs) '
                        "VALUES (1, 'Priest', 'Discipline', 'hps', 5, now(), '{}')"))
        db.commit()
    assert not is_current(gamma.id)
    prepare_guild(gamma.id)
    assert is_current(gamma.id)
    with store.session() as db:
        assert db.execute(text('SELECT difficulty FROM "guild_zz_test_gamma"."improve_references"')).scalars().all() == [5]
        columns = [r[0] for r in db.execute(text(
            "SELECT a.attname FROM pg_constraint c "
            "CROSS JOIN LATERAL unnest(c.conkey) WITH ORDINALITY AS k(attnum, pos) "
            "JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.attnum "
            "WHERE c.conrelid = 'guild_zz_test_gamma.improve_references'::regclass AND c.conname = 'uq_improve_reference' "
            "ORDER BY k.pos"))]
    assert columns == ["encounter_id", "class_name", "spec", "metric", "bracket", "difficulty"]


def test_a_log_is_imported_into_a_guilds_schema_on_postgresql(hosted):
    """The engine unchanged on PostgreSQL: the ingestion tests' recorded log, imported by the hosted queue
    with the real ingest_report into the guild's schema (tests/test_ingestion.py has the same import on SQLite)."""
    from unittest.mock import patch
    from tests.test_ingestion import _make_wcl_mock
    from app.models import Fight, Report
    with patch("app.services.ingestion.WCLClient", return_value=_make_wcl_mock()):
        queue = HostedImportQueue()                     # the real ingest_report
        queue.enqueue("ABCDEFGH12345678", "Sample", guild="zz-test-alpha")
        jobs = queue.run_for(60)
    assert [(j["code"], j["status"], j["message"]) for j in jobs] == [("ABCDEFGH12345678", "done", "3 Mythic pulls")]
    assert not queue.active()
    with database.session_for("zz-test-alpha") as db:
        assert db.query(Report).count() == 1 and db.query(Fight).count() == 3
        assert db.query(Raider).filter_by(name="Alpha Raider").count() == 1     # what was there is still there
    with database.session_for("zz-test-beta") as db:
        assert db.query(Report).count() == 0 and db.query(Fight).count() == 0    # the other guild's: untouched
    # ... and the app reads it back, from its endpoints. This visitor looks at that guild (app/main.py puts the
    # choice in a context variable, so it is set here for the test's main thread, where the test client runs the app).
    from fastapi.testclient import TestClient
    from app.main import app
    token = guilds.use_guild("zz-test-alpha")
    try:
        client = TestClient(app)
        for path in ("/api/dashboard", "/api/context", "/api/bosses", "/api/mechanics", "/api/tools",
                     "/guilds/renames", "/api/raiders/1"):
            answer = client.get(path)
            assert answer.status_code == 200, (path, answer.text[:300])
    finally:
        guilds.forget_guild(token)


def _taker_went_silent(job_id: int) -> None:
    """Make a running job look like its taker was cut off LEASE_S ago."""
    with store.session() as db:
        db.execute(update(store.jobs_table).where(store.jobs_table.c.id == job_id)
                   .values(started_at=datetime.now(timezone.utc)
                           - timedelta(seconds=HostedImportQueue.LEASE_S + 60)))
        db.commit()


def test_the_import_queue_keeps_its_jobs_in_the_database(hosted):
    """The hosted queue: its jobs are rows every server sees; one job runs at a time on all servers together;
    a job a server was cut off on is taken up again, up to a number of attempts."""
    ran = []

    def ingest(code, db, force=False, update=False):
        ran.append(code)
        if code == "bad":
            raise RuntimeError("No mythic boss fights in that log")
        return SimpleNamespace(title=f"Raid {code}", fights=[1, 2, 3])

    server = HostedImportQueue(ingest=ingest, session_factory=lambda guild: MagicMock())   # the fake ingest
    other = HostedImportQueue(ingest=ingest, session_factory=lambda guild: MagicMock())     # another server
    with store.session() as db:       # whatever an earlier test left in the queue (a finished import)
        db.execute(delete(store.jobs_table).where(store.jobs_table.c.guild_id.startswith(PREFIX)))
        db.commit()
    first = server.enqueue("abc", "ABC", guild="zz-test-alpha")
    assert first["status"] == "queued" and first["guild"] == "zz-test-alpha" and first["title"] == "ABC"
    assert server.enqueue("abc", "changed", guild="zz-test-alpha")["title"] == "ABC"      # waiting: left alone
    assert other.enqueue("abc", "the other guild's job", guild="zz-test-beta")["title"] == "the other guild's job"
    assert server.active() and other.active("zz-test-beta") and not server.active("zz-test-gamma")
    assert [j["guild"] for j in other.jobs()] == ["zz-test-alpha", "zz-test-beta"]   # one queue, order kept

    taken = server._take()                       # one job at a time on all servers together
    assert taken["code"] == "abc" and taken["guild_id"] == "zz-test-alpha" and taken["attempts"] == 1
    assert other._take() is None
    server._do(taken)
    assert ran == ["abc"]
    assert server.jobs()[0] == {"code": "abc", "title": "Raid abc", "status": "done", "message": "3 Mythic pulls",
                                "update": False, "live": False, "new_pulls": 3, "guild": "zz-test-alpha",
                                "quiet_empty": False}
    assert server.enqueue("abc", "once more", guild="zz-test-alpha")["title"] == "once more"   # finished: replaced
    server.enqueue("bad", guild="zz-test-alpha")
    jobs = server.run_for(5)                     # anyone's request continues the queue
    assert ran == ["abc", "abc", "abc", "bad"]
    assert [(j["guild"], j["status"]) for j in jobs] == [
        ("zz-test-beta", "done"), ("zz-test-alpha", "done"), ("zz-test-alpha", "failed")]
    assert jobs[2]["message"] == "No mythic boss fights in that log" and not server.active()

    server.enqueue("stuck", guild="zz-test-alpha")
    server.enqueue("after", guild="zz-test-alpha")
    stuck = server._take()                       # taken, then its server is cut off
    assert stuck["code"] == "stuck" and stuck["attempts"] == 1
    assert other._take() is None                 # as long as its lease lasts, it is that server's
    _taker_went_silent(stuck["id"])
    taken = server._take()                       # cut off once: a log never tried goes first, it doesn't
    assert taken["code"] == "after" and taken["attempts"] == 1   # hold the others up
    server._do(taken)
    for attempt in range(2, server.MAX_ATTEMPTS + 1):   # then it is taken again, and cut off again
        stuck = server._take()
        assert stuck["code"] == "stuck" and stuck["attempts"] == attempt
        _taker_went_silent(stuck["id"])
    assert server._take() is None                # past the attempts: it fails, and nothing else waits
    stuck_job = next(j for j in other.jobs() if j["code"] == "stuck")
    assert stuck_job["status"] == "failed" and f"{server.MAX_ATTEMPTS} times" in stuck_job["message"]
    assert ran[-1] == "after"

    finished = other.clear_finished()            # any server's page collects them
    assert sorted(j["code"] for j in finished) == ["abc", "abc", "after", "bad", "stuck"]
    assert server.jobs() == [] and not other.active()


def test_a_job_interrupted_by_warcraft_logs_wait_goes_back_in_the_queue(hosted, monkeypatch):
    """Warcraft Logs said to wait in the middle of an import: the job isn't failed and its attempt isn't used
    up. It goes back in the queue, and nothing is taken anywhere until Warcraft Logs allows requests again
    (app/services/wcl.py)."""
    from app.services import wcl as wcl_module
    from app.services.wcl import WCLRateLimited, wcl_waiting_until
    until = datetime.now(timezone.utc) + timedelta(minutes=47)

    def ingest(code, db, force=False, update=False):
        raise WCLRateLimited(until.timestamp())

    queue = HostedImportQueue(ingest=ingest, session_factory=lambda guild: MagicMock())
    with store.session() as db:       # whatever an earlier test left in the queue
        db.execute(delete(store.jobs_table).where(store.jobs_table.c.guild_id.startswith(PREFIX)))
        db.commit()
    queue.enqueue("waiting", guild="zz-test-alpha")
    monkeypatch.setattr(wcl_module, "_now", lambda: until.timestamp() - 60)
    jobs = queue.run_for(5)
    assert [(j["code"], j["status"], j["message"]) for j in jobs] == [
        ("waiting", "queued", f"Warcraft Logs allows requests again at "
                              f"{datetime.fromtimestamp(until.timestamp()).strftime('%H:%M')}.")]
    with store.session() as db:
        assert db.execute(select(store.jobs_table.c.attempts)).scalars().all() == [0]
    assert wcl_waiting_until() == until
    assert queue._take() is None and queue.run_for(5) == jobs       # nothing moves before then
    monkeypatch.setattr(wcl_module, "_now", lambda: until.timestamp() + 1)
    assert wcl_waiting_until() is None
    row = queue._take()                                             # the time is up: the queue goes on
    assert row["code"] == "waiting" and row["attempts"] == 1


def test_dropping_a_guilds_schema_removes_its_tables(hosted):
    assert is_current("zz-test-beta")
    store.drop_schema("zz-test-beta")
    assert not is_current("zz-test-beta")
    with database.session_for("zz-test-alpha") as db:  # the other guild is untouched
        assert db.query(Raider).filter_by(name="Alpha Raider").count() == 1
