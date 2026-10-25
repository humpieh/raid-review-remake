"""Live mode: which log it follows, import vs update, turning itself off."""
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

from app.models import Report, Tier
from app.services import live_import
from app.services.live_import import IDLE_OFF_S, LIVE_WITHIN_MS, LiveImporter

NOW = 10_000_000.0   # seconds


def _report(code, end_ms):
    return {"code": code, "title": f"Raid {code}", "startTime": end_ms - 3_600_000, "endTime": end_ms}


def _setup(db, monkeypatch, reports):
    queue = MagicMock()
    monkeypatch.setattr(live_import.wcl_auth, "get_user_token", lambda: "tok")
    monkeypatch.setattr(live_import, "SessionLocal", lambda: db)
    monkeypatch.setattr(live_import, "import_queue", queue)
    monkeypatch.setattr(db, "close", lambda: None)
    fetch = patch("app.routers.wcl._fetch_my_reports", return_value={"reports": reports})
    return queue, fetch


def _live(now=NOW):
    live = LiveImporter()
    live.enabled, live.last_new_pull = True, datetime.fromtimestamp(now)
    return live


def test_imports_the_live_log_then_updates_it(db, monkeypatch):
    reports = [_report("LIVE", NOW * 1000 - 60_000), _report("OLD", NOW * 1000 - LIVE_WITHIN_MS - 1)]
    queue, fetch = _setup(db, monkeypatch, reports)
    live = _live()
    with fetch as f:
        assert live.check(now=NOW) == "LIVE"
        queue.enqueue.assert_called_with("LIVE", "Raid LIVE", update=False, live=True)
        tier = Tier(name="Zone", wcl_zone_id=1)
        db.add(tier)
        db.flush()
        db.add(Report(wcl_code="LIVE", tier_id=tier.id, ingested_at=datetime.utcnow()))
        db.commit()
        assert live.check(now=NOW + 60) == "LIVE"
        queue.enqueue.assert_called_with("LIVE", "Raid LIVE", update=True, live=True)
        assert f.call_count == 1   # the log list isn't read again every minute


def test_no_live_log_queues_nothing(db, monkeypatch):
    queue, fetch = _setup(db, monkeypatch, [_report("OLD", NOW * 1000 - LIVE_WITHIN_MS - 1)])
    with fetch:
        assert _live().check(now=NOW) is None
    queue.enqueue.assert_not_called()


def test_turns_off_after_an_idle_hour(db, monkeypatch):
    queue, fetch = _setup(db, monkeypatch, [_report("LIVE", NOW * 1000)])
    live = _live(NOW - IDLE_OFF_S - 1)
    with fetch:
        assert live.check(now=NOW) is None
    assert live.enabled is False
    queue.enqueue.assert_not_called()


def test_new_pull_resets_the_idle_clock():
    live = _live(NOW - 600)
    before = live.last_new_pull
    live.note_new_pulls(0)
    assert live.last_new_pull == before
    live.note_new_pulls(2)
    assert live.last_new_pull - before > timedelta(seconds=500)


def test_finish_is_quiet_for_live_checks_with_nothing_new(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.routers import wcl as wcl_router
    client = TestClient(app)   # no `with`: skip lifespan
    queue = MagicMock()
    monkeypatch.setattr(wcl_router, "import_queue", queue)
    job = {"code": "A", "title": "Raid", "update": True, "live": True}
    queue.clear_finished.return_value = [
        {**job, "status": "done", "message": "0 new pulls", "new_pulls": 0},
        {**job, "code": "B", "update": False, "status": "failed", "new_pulls": 0,
         "message": "No mythic boss fights found in this report. Make sure…"},
    ]
    assert client.post("/wcl/import/finish").json() == {"done": 0, "failed": 0, "reload": False}
    queue.clear_finished.return_value = [{**job, "status": "done", "message": "1 new pull", "new_pulls": 1}]
    assert client.post("/wcl/import/finish").json() == {"done": 1, "failed": 0, "reload": True}


def test_status_shows_the_last_sync_and_pull_count():
    live = _live()
    assert live.status()["last_sync"] is None
    live.note_new_pulls(1, total=14)
    s = live.status()
    assert s["pulls"] == 14 and s["last_sync"]
