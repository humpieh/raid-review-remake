"""Tests for the "your logs" dropdown endpoints (WCL mocked, no network)."""
from datetime import datetime
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.database import get_db
from app.main import app
from app.models import Report, Tier
from app.routers import wcl as wcl_router


@pytest.fixture()
def client(db):
    app.dependency_overrides[get_db] = lambda: db
    wcl_router._reports_cache.clear()
    yield TestClient(app)   # no `with`: skip lifespan (migrations target the real DB)
    app.dependency_overrides.clear()


def _report(code, start, guild=None):
    return {"code": code, "title": f"Raid {code}", "startTime": start, "endTime": start + 1,
            "visibility": "unlisted", "zone": {"name": "Zone"}, "owner": {"name": "Me"},
            "guild": {"name": guild} if guild else None}


def test_reports_signed_out(client):
    with patch("app.routers.wcl.wcl_auth.get_user_token", return_value=None):
        assert client.get("/wcl/reports").json() == {"signed_in": False}


@patch("app.services.guild_logs.WCLClient")
def test_reports_of_main_found_by_name_then_by_id(mock_cls, client, db):
    from app import guilds
    wcl = mock_cls.return_value
    wcl.fetch_current_user.return_value = {
        "id": 7, "name": "Someone",
        "guilds": [{"id": 1, "name": "Testguild", "server": {"name": "Ravencrest", "region": {"slug": "eu"}}},
                   {"id": 2, "name": "Other Guild"}],
    }
    wcl.fetch_reports.side_effect = lambda guild_id=None: (
        [_report("SSSSSSSSSSSSSSSS", 100, "Testguild"), _report("TTTTTTTTTTTTTTTT", 300, "Testguild")]
        if guild_id == 1 else [_report("OOOOOOOOOOOOOOOO", 200, "Other Guild")])
    tier = Tier(name="Zone", wcl_zone_id=1)
    db.add(tier)
    db.flush()
    db.add(Report(wcl_code="SSSSSSSSSSSSSSSS", tier_id=tier.id, ingested_at=datetime.utcnow()))
    db.commit()

    with patch("app.routers.wcl.wcl_auth.get_user_token", return_value="tok"):
        data = client.get("/wcl/reports").json()

    assert data["signed_in"] and data["user"] == "Someone"
    assert data["guild"] == "Testguild" and data["guild_missing"] is None
    assert [r["code"][0] for r in data["reports"]] == ["T", "S"]   # newest first
    assert [r["imported"] for r in data["reports"]] == [False, True]
    wcl.fetch_reports.assert_called_once_with(guild_id=1)   # no personal logs, no other guilds
    g = guilds.get("main")
    assert (g.wcl_id, g.server, g.region) == (1, "Ravencrest", "eu")   # remembered


@patch("app.services.guild_logs.WCLClient")
def test_reports_of_the_shown_guild(mock_cls, client):
    from app import guilds
    other = guilds.add("Rival", server="Kazzak", server_slug="kazzak", region="eu", wcl_id=42)
    guilds.select(other.id)
    wcl = mock_cls.return_value
    wcl.fetch_current_user.return_value = {"id": 7, "name": "Someone", "guilds": []}
    wcl.fetch_reports.return_value = [_report("RRRRRRRRRRRRRRRR", 100, "Rival")]
    with patch("app.routers.wcl.wcl_auth.get_user_token", return_value="tok"):
        data = client.get("/wcl/reports").json()
    assert data["guild"] == "Rival" and [r["code"] for r in data["reports"]] == ["RRRRRRRRRRRRRRRR"]
    wcl.fetch_reports.assert_called_once_with(guild_id=42)


@patch("app.services.guild_logs.WCLClient")
def test_reports_guild_missing(mock_cls, client):
    mock_cls.return_value.fetch_current_user.return_value = {"id": 7, "name": "Someone", "guilds": [{"id": 2, "name": "Nope"}]}
    with patch("app.routers.wcl.wcl_auth.get_user_token", return_value="tok"):
        data = client.get("/wcl/reports").json()
    assert data["guild_missing"] == "Testguild" and data["reports"] == []


def test_import_endpoints_queue_and_summarise(client):
    from app.services.import_queue import ImportQueue
    queue = ImportQueue(ingest=lambda *a, **k: None)
    queue._run = lambda: None   # worker does nothing: inspect what got queued, then fake the results
    with patch("app.routers.wcl.import_queue", queue), patch.object(queue, "enqueue", wraps=queue.enqueue) as enq:
        resp = client.post("/wcl/import", json={"logs": [
            {"code": "A" * 16, "title": "Night A", "force": False},
            {"code": "B" * 16, "title": "Night B", "force": True},
            {"code": "C" * 16, "title": "Night C", "update": True},
        ]})
        assert [j["status"] for j in resp.json()["jobs"]] == ["queued", "queued", "queued"]
        assert enq.call_args_list[1].args == ("B" * 16, "Night B", True, False)
        assert enq.call_args_list[2].args == ("C" * 16, "Night C", False, True)
        assert client.get("/wcl/import/status").json()["active"] is True

        queue._jobs[("main", "A" * 16)].status = "done"
        queue._jobs[("main", "B" * 16)].status, queue._jobs[("main", "B" * 16)].message = "failed", "boom"
        queue._jobs[("main", "C" * 16)].status, queue._jobs[("main", "C" * 16)].message = "done", "4 new pulls"
        assert client.post("/wcl/import/finish").json() == {"done": 2, "failed": 1, "reload": True}
        assert client.get("/wcl/import/status").json() == {"active": False, "jobs": [], "waitingForWcl": None}


def test_login_redirects_to_wcl_with_state(client):
    resp = client.get("/auth/wcl/login", follow_redirects=False)
    assert resp.status_code == 302
    loc = resp.headers["location"]
    assert loc.startswith("https://www.warcraftlogs.com/oauth/authorize?")
    assert "redirect_uri=http%3A%2F%2Ftestserver%2Fauth%2Fwcl%2Fcallback" in loc and "state=" in loc


def test_callback_rejects_state_mismatch(client):
    client.get("/auth/wcl/login", follow_redirects=False)
    with patch("app.routers.wcl.wcl_auth.exchange_code") as exchange:
        client.get("/auth/wcl/callback?code=x&state=wrong", follow_redirects=False)
    exchange.assert_not_called()
