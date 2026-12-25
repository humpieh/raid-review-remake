"""Tests for the "your logs" dropdown endpoints (WCL mocked, no network)."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import httpx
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


def _start_sign_in(client, next=""):
    """The sign-in's first step, with a state the test knows; the session keeps it and the page to come back to."""
    from urllib.parse import quote
    with patch("app.routers.wcl.wcl_auth.new_state", return_value="the-state"):
        assert client.get(f"/auth/wcl/login?next={quote(next, safe='')}", follow_redirects=False).status_code == 302


def _finish(client, query, **exchange):
    with patch("app.routers.wcl.wcl_auth.exchange_code", **exchange):
        return client.get(f"/auth/wcl/callback?{query}", follow_redirects=False)


def test_the_sign_in_comes_back_to_the_page_it_started_from(client):
    """A server-rendered page passes where it is (wcl-logs.js), and is told how the sign-in went there."""
    _start_sign_in(client, "/tiers")
    back = _finish(client, "code=x&state=the-state")
    assert back.status_code == 302 and back.headers["location"] == "/tiers"
    page = client.get("/tiers")
    assert page.status_code == 200 and "Signed in to Warcraft Logs." in page.text
    assert "Signed in to Warcraft Logs." not in client.get("/tiers").text     # said once

    _start_sign_in(client, "/tiers")
    _finish(client, "error=access_denied&state=the-state")
    assert "Warcraft Logs sign-in was cancelled" in client.get("/tiers").text


def test_signing_in_from_the_app_comes_back_to_its_page_and_says_how_it_went_there(client):
    """The app's Ingest page passes its address, and comes back to it with the outcome in the address: the app
    shows no flash messages, so one would wait there until a server-rendered page is opened."""
    import httpx
    for query, outcome in (("code=x&state=the-state", "signed-in"), ("code=&state=the-state", "cancelled"),
                           ("code=x&state=wrong", "failed")):
        _start_sign_in(client, "/live/#/ingest")
        assert _finish(client, query).headers["location"] == f"/live/#/ingest?wcl={outcome}"
    _start_sign_in(client, "/live/#/ingest")
    down = _finish(client, "code=x&state=the-state", side_effect=httpx.ConnectError("down"))
    assert down.headers["location"] == "/live/#/ingest?wcl=failed"
    for said in ("Signed in to Warcraft Logs.", "sign-in was cancelled", "sign-in failed"):
        assert said not in client.get("/tiers").text          # nothing is left for a page to show later

    # The outcome goes after what the page's address already asks for; a bare app address opens on Ingest,
    # the page that says it.
    _start_sign_in(client, "/live/#/ingest?refresh=1")
    assert _finish(client, "code=x&state=the-state").headers["location"] == "/live/#/ingest?refresh=1&wcl=signed-in"
    _start_sign_in(client, "/live/")
    assert _finish(client, "code=x&state=the-state").headers["location"] == "/live/#/ingest?wcl=signed-in"


def test_the_sign_in_never_comes_back_to_another_site(client):
    _start_sign_in(client, "https://evil.example")
    assert _finish(client, "code=x&state=the-state").headers["location"] == "/dashboard"   # home: the desktop app


def test_dropdown_offers_the_two_buttons_and_cancel():
    """The server-rendered pages' Ingest dropdown offers what the app's Ingest page does (owner, 2026-12-24):
    the two buttons that import by what the logs hold, a cancel per waiting log, and "Cancel all queued"."""
    app_dir = Path(__file__).parent.parent / "app"
    page = (app_dir / "templates" / "base.html").read_text(encoding="utf-8")
    script = (app_dir / "static" / "wcl-logs.js").read_text(encoding="utf-8")
    for name in ("wclImportMythic", "wclImportHeroic", "wclCancelAll", "wclQueueNote", "wclPoints"):
        assert f'id="{name}"' in page
        assert f"'{name}" in script


def test_points_are_warcraft_logs_own_count_of_the_hour(client):
    """GET /wcl/points (owner, 2026-12-25: shown on Ingest): Warcraft Logs' own count of the hour's points and
    when they come back, asked at most once a minute whoever asks (the read is a request itself)."""
    wcl_router._points_read.clear()
    answer = {"rateLimitData": {"limitPerHour": 1000, "pointsSpentThisHour": 78, "pointsResetIn": 1500}}
    with patch("app.services.guild_logs.client_for") as make:
        make.return_value.query.return_value = answer
        first = client.get("/wcl/points").json()
        again = client.get("/wcl/points").json()
    assert (first["limit"], first["spent"]) == (1000, 78)
    comes_back = datetime.fromisoformat(first["resets_at"]) - datetime.now(timezone.utc)
    assert timedelta(seconds=1490) < comes_back <= timedelta(seconds=1510)
    assert again == first
    assert make.return_value.query.call_count == 1


def test_points_tell_when_warcraft_logs_allows_requests_again_while_the_site_waits(client):
    """Nothing is asked of Warcraft Logs while it said to wait: that time is the answer."""
    wcl_router._points_read.clear()
    until = datetime.now(timezone.utc) + timedelta(minutes=20)
    with patch("app.services.guild_logs.client_for") as make, \
            patch("app.routers.wcl.wcl_waiting_until", return_value=until):
        data = client.get("/wcl/points").json()
    assert data == {"limit": None, "spent": None, "resets_at": until.isoformat(timespec="seconds")}
    assert make.call_count == 0


def test_points_answer_a_failure_without_numbers(client):
    wcl_router._points_read.clear()
    with patch("app.services.guild_logs.client_for") as make:
        make.return_value.query.side_effect = httpx.ConnectError("no line")
        data = client.get("/wcl/points").json()
    assert (data["limit"], data["spent"], data["resets_at"]) == (None, None, None)
    assert data["error"] == "Warcraft Logs did not answer."
