"""Background import queue: sequential, de-duplicated, failure-tolerant."""
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

from app import guilds
from app.services.import_queue import ImportQueue


def _wait_idle(queue, timeout=5):
    deadline = time.time() + timeout
    while queue.active() and time.time() < deadline:
        time.sleep(0.01)
    assert not queue.active()


def test_cancel_takes_queued_jobs_out_and_leaves_the_running_one():
    """Owner, 2026-12-24: a way to interrupt a guild's imports. The log being imported finishes."""
    gate, started = threading.Event(), threading.Event()

    def ingest(code, db, force=False):
        started.set()
        gate.wait(5)
        return SimpleNamespace(title=f"Title {code}", fights=[1])

    queue = ImportQueue(ingest=ingest, session_factory=lambda guild: MagicMock())
    for guild in ("one", "two"):
        for code in ("1", "2", "3"):
            queue.enqueue(code, guild=guild)
    started.wait(5)
    try:
        assert [j["code"] for j in queue.jobs("one") if j["status"] == "queued"] == ["2", "3"]
        assert queue.cancel("one", "3") == 1
        assert queue.cancel("two", "9") == 0       # nothing of the sort is queued
        assert queue.cancel("one", "1") == 0       # the one being imported stays
        assert queue.cancel("one") == 1            # the rest of that guild's
        assert [j["code"] for j in queue.jobs("one")] == ["1"]
        assert [j["code"] for j in queue.jobs("two") if j["status"] == "queued"] == ["1", "2", "3"]
        assert queue.cancel() == 3                 # every guild's
    finally:
        gate.set()
    _wait_idle(queue)
    assert [(j["guild"], j["code"], j["status"]) for j in queue.jobs()] == [("one", "1", "done")]


def test_cancel_endpoint_takes_the_log_the_guild_or_everything():
    from unittest.mock import patch

    from fastapi.testclient import TestClient

    from app.main import app
    client = TestClient(app)   # no `with`: skip lifespan
    queue = MagicMock()
    queue.cancel.return_value = 2
    queue.active.return_value = False
    queue.jobs.return_value = []
    with patch("app.routers.wcl.import_queue", queue):
        shown = guilds.current_id()
        assert client.post("/wcl/import/cancel", json={"code": "ABCD" * 4}).json()["cancelled"] == 2
        queue.cancel.assert_called_with(shown, "ABCD" * 4)        # a log: of the guild the app shows
        client.post("/wcl/import/cancel", json={"guild": "d-rhuset"})
        queue.cancel.assert_called_with("d-rhuset", None)         # a guild's queued logs
        body = client.post("/wcl/import/cancel", json={}).json()
        queue.cancel.assert_called_with(None, None)               # every guild's
    assert set(body) == {"cancelled", "active", "jobs", "waitingForWcl"}


def test_jobs_run_one_at_a_time_in_order():
    running, peak, order, lock = 0, 0, [], threading.Lock()

    def ingest(code, db, force=False):
        nonlocal running, peak
        with lock:
            running += 1
            peak = max(peak, running)
            order.append(code)
        time.sleep(0.02)
        with lock:
            running -= 1
        return SimpleNamespace(title=f"Title {code}", fights=[1, 2])

    queue = ImportQueue(ingest=ingest, session_factory=lambda guild: MagicMock())
    for code in ("A", "B", "C"):
        queue.enqueue(code)
    _wait_idle(queue)

    assert order == ["A", "B", "C"] and peak == 1
    assert [(j["code"], j["status"], j["title"], j["message"]) for j in queue.jobs()] == [
        ("A", "done", "Title A", "2 Mythic pulls"),
        ("B", "done", "Title B", "2 Mythic pulls"),
        ("C", "done", "Title C", "2 Mythic pulls"),
    ]


def test_failure_does_not_stop_the_queue_and_rolls_back():
    sessions = []

    def session_factory(guild):
        sessions.append(MagicMock())
        return sessions[-1]

    def ingest(code, db, force=False):
        if code == "BAD":
            raise ValueError("No mythic boss fights found")
        return SimpleNamespace(title=code, fights=[])

    queue = ImportQueue(ingest=ingest, session_factory=session_factory)
    queue.enqueue("BAD")
    queue.enqueue("GOOD")
    _wait_idle(queue)

    jobs = {j["code"]: j for j in queue.jobs()}
    assert jobs["BAD"]["status"] == "failed" and jobs["BAD"]["message"] == "No mythic boss fights found"
    assert jobs["GOOD"]["status"] == "done"
    sessions[0].rollback.assert_called_once()
    assert all(s.close.called for s in sessions)


def test_queued_log_is_not_queued_twice_and_force_is_passed():
    gate = threading.Event()
    calls = []

    def ingest(code, db, force=False):
        calls.append((code, force))
        gate.wait(2)
        return SimpleNamespace(title=code, fights=[])

    queue = ImportQueue(ingest=ingest, session_factory=lambda guild: MagicMock())
    queue.enqueue("A", force=True)
    queue.enqueue("A")            # already running -> ignored
    queue.enqueue("B")
    queue.enqueue("B")            # already queued -> ignored
    gate.set()
    _wait_idle(queue)
    assert calls == [("A", True), ("B", False)]


def test_clear_finished_returns_and_removes_only_finished():
    queue = ImportQueue(ingest=lambda c, db, force=False: SimpleNamespace(title=c, fights=[]), session_factory=lambda guild: MagicMock())
    queue.enqueue("A")
    _wait_idle(queue)
    assert [j["code"] for j in queue.clear_finished()] == ["A"]
    assert queue.jobs() == []


def test_a_request_never_does_the_work_on_the_desktop_app():
    """The hosted queue's run_for does the queue's work in the request that asks (HostedImportQueue). Here the
    thread does it: run_for only reports, however long it is given."""
    seen = []

    def ingest(code, db, force=False):
        seen.append(threading.current_thread().name)
        return SimpleNamespace(title=code, fights=[1])

    queue = ImportQueue(ingest=ingest, session_factory=lambda guild: MagicMock())
    queue.enqueue("A", guild="g")
    jobs = queue.run_for(30)
    assert "MainThread" not in seen and [j["code"] for j in jobs] == ["A"]
    assert all(j["guild"] == "g" for j in queue.jobs("g")) and queue.jobs("other") == []
