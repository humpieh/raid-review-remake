"""Auto-import: which reports get queued."""
from datetime import datetime
from unittest.mock import MagicMock, patch

from app.models import Report, Tier
from app.services import auto_import
from app.services.auto_import import FINISHED_AFTER_MS, AutoImporter

NOW = 10_000_000_000


def _report(code, start, end):
    return {"code": code, "title": f"Raid {code}", "startTime": start, "endTime": end}


def test_queues_finished_unimported_reports_oldest_first(db, monkeypatch):
    tier = Tier(name="Zone", wcl_zone_id=1)
    db.add(tier)
    db.flush()
    db.add(Report(wcl_code="DONE", tier_id=tier.id, ingested_at=datetime.utcnow()))
    db.commit()
    reports = [
        _report("LIVE", NOW - 3_600_000, NOW - 60_000),                       # ended a minute ago: still raiding
        _report("NEW2", NOW - 7_200_000, NOW - FINISHED_AFTER_MS - 1),
        _report("NEW1", NOW - 90_000_000, NOW - 86_000_000),
        _report("DONE", NOW - 99_000_000, NOW - 98_000_000),                  # already imported
        _report("BUSY", NOW - 95_000_000, NOW - 94_000_000),                  # already queued
    ]
    queue = MagicMock()
    queue.jobs.return_value = [{"code": "BUSY"}]
    monkeypatch.setattr(auto_import, "is_enabled", lambda g: True)
    monkeypatch.setattr(auto_import.wcl_auth, "get_user_token", lambda: "tok")
    monkeypatch.setattr(auto_import, "session_for", lambda g: db)
    monkeypatch.setattr(auto_import, "import_queue", queue)
    monkeypatch.setattr(db, "close", lambda: None)
    with patch("app.services.guild_logs.guild_reports", return_value={"reports": reports}) as fetch:
        queued = AutoImporter().check("other", now_ms=NOW)
    assert fetch.call_args.args == ("tok", "other")
    assert queued == ["NEW1", "NEW2"]
    assert [c.args[0] for c in queue.enqueue.call_args_list] == ["NEW1", "NEW2"]
    assert {c.kwargs["guild"] for c in queue.enqueue.call_args_list} == {"other"}
    queue.jobs.assert_called_with("other")


def test_does_nothing_when_off_or_signed_out(monkeypatch):
    monkeypatch.setattr(auto_import, "is_enabled", lambda g: False)
    assert AutoImporter().check("myguild", now_ms=NOW) == []
    monkeypatch.setattr(auto_import, "is_enabled", lambda g: True)
    monkeypatch.setattr(auto_import.wcl_auth, "get_user_token", lambda: None)
    assert AutoImporter().check("myguild", now_ms=NOW) == []


def test_setting_is_per_guild(registry):
    from app import guilds
    other = guilds.add("Other", server="Ravencrest", server_slug="ravencrest", region="eu", wcl_id=7)
    assert auto_import.is_enabled("myguild") is False
    auto_import.set_enabled("myguild", True)
    assert auto_import.is_enabled("myguild") is True
    assert auto_import.is_enabled(other.id) is False
