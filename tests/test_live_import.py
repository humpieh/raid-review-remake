"""Live mode: which log it follows, import vs update, turning itself off."""
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

from app.models import Report, Tier
from app.services import live_import
from app.services.live_import import CHECK_EVERY_S, IDLE_OFF_S, LIVE_WITHIN_MS, LiveImporter, LiveImports

NOW = 10_000_000.0   # seconds


def _report(code, end_ms):
    return {"code": code, "title": f"Raid {code}", "startTime": end_ms - 3_600_000, "endTime": end_ms}


def _setup(db, monkeypatch, reports):
    queue = MagicMock()
    monkeypatch.setattr(live_import.wcl_auth, "get_user_token", lambda: "tok")
    monkeypatch.setattr(live_import, "session_for", lambda g: db)
    monkeypatch.setattr(live_import, "import_queue", queue)
    monkeypatch.setattr(db, "close", lambda: None)
    fetch = patch("app.services.guild_logs.guild_reports", return_value={"reports": reports})
    return queue, fetch


def _live(now=NOW, guild="main"):
    live = LiveImporter(guild)
    live.enabled, live.last_new_pull = True, datetime.fromtimestamp(now)
    return live


def test_imports_the_live_log_then_updates_it(db, monkeypatch):
    reports = [_report("LIVE", NOW * 1000 - 60_000), _report("OLD", NOW * 1000 - LIVE_WITHIN_MS - 1)]
    queue, fetch = _setup(db, monkeypatch, reports)
    live = _live()
    with fetch as f:
        assert live.check(now=NOW) == "LIVE"
        queue.enqueue.assert_called_with("LIVE", "Raid LIVE", update=False, live=True, guild="main")
        tier = Tier(name="Zone", wcl_zone_id=1)
        db.add(tier)
        db.flush()
        db.add(Report(wcl_code="LIVE", tier_id=tier.id, ingested_at=datetime.utcnow()))
        db.commit()
        assert live.check(now=NOW + 60) == "LIVE"
        queue.enqueue.assert_called_with("LIVE", "Raid LIVE", update=True, live=True, guild="main")
        assert f.call_count == 1   # the log list isn't read again on every check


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
         "message": "No Heroic or Mythic boss fights found in this report. Make sure…"},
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


def test_combat_log_tail_reports_mythic_pulls_that_end(tmp_path):
    from app.services.combat_log import CombatLogTail
    old = tmp_path / "WoWCombatLog-102526_202827.txt"
    old.write_bytes(b'10/25/2026 21:00:00.0000  ENCOUNTER_END,3176,"Ula\'tek",16,20,0,95000\r\n')
    tail = CombatLogTail(str(tmp_path))
    assert tail.poll() == []   # what was logged before live mode isn't news
    with open(old, "ab") as f:
        f.write(b'10/25/2026 21:05:00.0000  SPELL_DAMAGE,Player-1,"A",0x0,0x0\r\n'
                b'10/25/2026 21:06:00.0000  ENCOUNTER_END,3101,"Kystia Manaheart",8,5,1,112820\r\n'   # M+
                b'10/25/2026 21:07:00.0000  ENCOUNTER_END,3176,"Ula\'tek",16,20,1,2')   # line not finished
    assert tail.poll() == []
    with open(old, "ab") as f:
        f.write(b'40000\r\n')
    assert tail.poll() == [{"name": "Ula'tek", "kill": True, "fight_ms": 240000}]
    new = tmp_path / "WoWCombatLog-102626_190000.txt"   # /combatlog started again: read from its start
    new.write_bytes(b'10/26/2026 19:30:00.0000  ENCOUNTER_END,3176,"Ula\'tek",16,20,0,30000\r\n')
    import os
    os.utime(new, (old.stat().st_mtime + 10,) * 2)
    assert tail.poll() == [{"name": "Ula'tek", "kill": False, "fight_ms": 30000}]
    assert CombatLogTail(str(tmp_path / "missing")).poll() == []


def test_a_pull_ending_in_the_combat_log_brings_updates_forward():
    live = _live()
    assert live.due(now=NOW)                 # the every-minute update
    assert not live.due(now=NOW + 1)
    live.pull_ended({"name": "Ula'tek", "kill": False, "fight_ms": 1}, now=NOW + 10)
    assert not live.due(now=NOW + 11)
    assert live.due(now=NOW + 13)            # 3 s after it ended
    assert not live.due(now=NOW + 14)
    assert live.due(now=NOW + 18)            # 8 s
    live.note_new_pulls(1, total=5)          # WCL has it: no more retries
    assert not live.due(now=NOW + 26)
    assert live.due(now=NOW + 18 + CHECK_EVERY_S)   # back to the regular interval


def test_each_guild_follows_its_own_log(db, monkeypatch):
    queue = MagicMock()
    monkeypatch.setattr(live_import.wcl_auth, "get_user_token", lambda: "tok")
    monkeypatch.setattr(live_import, "session_for", lambda g: db)
    monkeypatch.setattr(live_import, "import_queue", queue)
    monkeypatch.setattr(db, "close", lambda: None)
    logs = {"main": [_report("OURS", NOW * 1000)], "rival": [_report("THEIRS", NOW * 1000)]}
    with patch("app.services.guild_logs.guild_reports", side_effect=lambda tok, g: {"reports": logs[g]}):
        assert _live(guild="main").check(now=NOW) == "OURS"
        assert _live(guild="rival").check(now=NOW) == "THEIRS"
    assert [c.kwargs["guild"] for c in queue.enqueue.call_args_list] == ["main", "rival"]


def test_several_guilds_live_at_once(monkeypatch, tmp_path):
    monkeypatch.setattr(live_import.settings, "wow_logs_dir", str(tmp_path))
    imports = LiveImports()
    monkeypatch.setattr(imports, "_run", lambda: None)   # no thread work in a test
    imports.set_enabled("main", True)
    imports.set_enabled("rival", True)
    assert {i.guild for i in imports.live()} == {"main", "rival"}
    assert imports.status("main")["others_live"] == ["rival"]
    imports.set_enabled("main", False)
    assert [i.guild for i in imports.live()] == ["rival"] and imports._tail is not None
    imports.forget("rival")
    assert imports.live() == []
