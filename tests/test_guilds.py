"""Tracked guilds: a database per guild, the dropdown's endpoints, and adding a guild from one of its logs."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app import guilds
from app.main import app


def test_a_fresh_install_tracks_no_guild_and_shows_the_welcome_page(registry, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "wcl_client_id", "id")
    monkeypatch.setattr(settings, "wcl_client_secret", "secret")
    registry.unlink()
    assert guilds.all_guilds() == [] and guilds.current_id() == "" and guilds.current() is None
    client = TestClient(app)
    browser = {"accept": "text/html"}
    assert client.get("/", headers=browser, follow_redirects=False).headers["location"] == "/welcome"
    # Nothing else answers before a guild is tracked (app/main.py, needs_a_guild): a page a browser asks for is
    # sent on to the welcome page, and a request from the app (its shell asks /api/context) is refused.
    resp = client.get("/bookmarked", headers=browser, follow_redirects=False)
    assert resp.status_code == 302 and resp.headers["location"] == "/welcome"
    assert client.get("/api/context").status_code == 409
    assert client.get("/wcl/reports").status_code == 409
    page = client.get("/welcome").text
    assert 'data-ui="welcome-add"' in page
    g = guilds.add("First", wcl_id=5)
    assert guilds.current_id() == g.id   # the only guild is the shown one
    assert client.get("/welcome", follow_redirects=False).headers["location"] == "/live/"
    # The front page is the Angular app (/live/), on the hosted site and in the desktop app alike.
    assert client.get("/", headers=browser, follow_redirects=False).headers["location"] == "/live/"


def test_the_welcome_page_asks_for_the_wcl_client_checks_it_and_saves_it(registry, monkeypatch, tmp_path):
    from app.config import settings
    from app.routers import guilds as guilds_router
    monkeypatch.setattr(settings, "wcl_client_id", "")
    monkeypatch.setattr(settings, "wcl_client_secret", "")
    monkeypatch.delenv("WCL_CLIENT_ID", raising=False)   # the desktop app: no client from the host's environment
    monkeypatch.delenv("WCL_CLIENT_SECRET", raising=False)
    monkeypatch.setattr(guilds_router, "DATA_DIR", tmp_path)
    (tmp_path / ".env").write_text("WOW_LOGS_DIR=D:\\Logs\nWCL_CLIENT_ID=old\n", encoding="utf-8")
    registry.unlink()
    client = TestClient(app)
    assert 'data-ui="welcome-credentials"' in client.get("/welcome").text

    with patch.object(guilds_router.httpx, "post", return_value=SimpleNamespace(status_code=401)):
        resp = client.post("/settings/wcl-client", json={"client_id": "bad", "client_secret": "bad"})
    assert resp.status_code == 400 and "didn't accept" in resp.json()["detail"]
    assert settings.wcl_client_id == ""
    assert client.post("/settings/wcl-client", json={"client_id": " ", "client_secret": "x"}).status_code == 400

    with patch.object(guilds_router.httpx, "post", return_value=SimpleNamespace(status_code=200)) as post:
        assert client.post("/settings/wcl-client", json={"client_id": " abc ", "client_secret": "s3"}).json() == {"ok": True}
    assert post.call_args.kwargs["auth"] == ("abc", "s3")
    assert (settings.wcl_client_id, settings.wcl_client_secret) == ("abc", "s3")
    assert (tmp_path / ".env").read_text(encoding="utf-8").splitlines() == [
        "WOW_LOGS_DIR=D:\\Logs", "WCL_CLIENT_ID=abc", "WCL_CLIENT_SECRET=s3"]
    assert 'data-ui="welcome-add"' in client.get("/welcome").text


def test_on_a_hosted_deployment_the_welcome_page_cannot_replace_the_hosts_wcl_client(registry, monkeypatch):
    """The host supplies the Warcraft Logs client through the environment; the page that saves a pasted one refuses."""
    monkeypatch.setenv("WCL_CLIENT_SECRET", "from-the-host")
    registry.unlink()
    resp = TestClient(app).post("/settings/wcl-client", json={"client_id": "x", "client_secret": "y"})
    assert resp.status_code == 403 and "configured by the host" in resp.json()["detail"]


def test_with_an_access_key_the_site_is_private_until_a_visitor_brings_the_key(registry, monkeypatch):
    """The temporary gate for a hosted deployment, until officer logins exist (app/main.py)."""
    monkeypatch.setenv("ACCESS_KEY", "let-me-in")
    monkeypatch.delenv("CRON_SECRET", raising=False)
    registry.unlink()
    client = TestClient(app)
    assert client.get("/welcome").status_code == 403
    assert client.get("/welcome?key=wrong").status_code == 403
    assert client.get("/api/system/tick").status_code == 503   # the trigger's address isn't behind the gate
    opened = client.get("/welcome?key=let-me-in")
    assert opened.status_code == 200
    cookie = opened.headers["set-cookie"]
    assert cookie.startswith("rr_access=") and "HttpOnly" in cookie and "Secure" in cookie


def test_an_older_registry_keeps_its_first_guild_on_the_data_folder_database(registry, monkeypatch, tmp_path):
    import json
    monkeypatch.setattr(guilds, "DATA_DIR", tmp_path)
    (tmp_path / "raidreview.db").write_bytes(b"")
    registry.write_text(json.dumps({"selected": "old", "guilds": [{"id": "old", "name": "Old"}, {"id": "two", "name": "Two"}]}))
    old, two = guilds.all_guilds()
    assert old.db_path == tmp_path / "raidreview.db" and two.db_path == tmp_path / "guilds" / "two" / "raidreview.db"
    assert json.loads(registry.read_text())["version"] == guilds.VERSION


def test_add_select_label_remove():
    a = guilds.add("Rival", server="Kazzak", server_slug="kazzak", region="eu", wcl_id=1)
    b = guilds.add("Rival", server="Draenor", server_slug="draenor", region="eu", wcl_id=2)
    assert (a.id, b.id) == ("rival", "rival-draenor")
    assert guilds.labels() == {"main": "Testguild", "rival": "Rival (Kazzak)", "rival-draenor": "Rival (Draenor)"}
    guilds.update(a.id, label="Scout")
    assert guilds.label(a.id) == "Scout"
    assert guilds.find(wcl_id=2).id == b.id
    guilds.select(b.id)
    assert guilds.current_id() == b.id
    guilds.remove(b.id)
    assert guilds.current_id() == "main"
    guilds.remove("main")   # any guild can go, the shown one too
    assert guilds.current_id() == a.id


def test_rr_guild_pins_a_process(monkeypatch):
    g = guilds.add("Rival", wcl_id=1)
    monkeypatch.setenv("RR_GUILD", g.id)
    assert guilds.current_id() == g.id and guilds.selected_id() == "main"


def test_a_new_guild_gets_its_own_migrated_database():
    from app.database import session_for
    from app.db_setup import prepare_guild
    from app.models import RaiderRename, TrackedAbility
    g = guilds.add("Fresh Guild", wcl_id=9)
    prepare_guild(g.id)
    assert g.db_path.exists() and g.db_path.parent.name == g.id
    with session_for(g.id) as db:
        assert db.query(TrackedAbility).count() > 0
        assert db.query(RaiderRename).count() == 0


def test_import_jobs_are_kept_per_guild():
    from app.services.import_queue import ImportQueue
    q = ImportQueue(ingest=lambda *a, **k: None)
    q._run = lambda: None
    q.enqueue("A" * 16, guild="main")
    q.enqueue("A" * 16, guild="rival")   # same code, another guild: its own job
    assert [j["guild"] for j in q.jobs()] == ["main", "rival"]
    assert [j["guild"] for j in q.jobs("rival")] == ["rival"]
    assert q.active("rival") and not q.active("other")


@pytest.fixture()
def client():
    yield TestClient(app)   # no `with`: skip lifespan


def _report_info(guild_id=42):
    return {"title": "Their night", "zone": {"id": 46, "name": "The Raid"},
            "guild": {"id": guild_id, "name": "Rival", "server": {"name": "Kazzak", "slug": "kazzak", "region": {"slug": "EU"}}}}


def test_add_guild_from_a_log_imports_nothing(client):
    queue = MagicMock()
    with patch("app.services.guild_logs.report_guild", return_value=_report_info()), \
         patch("app.routers.guilds.import_queue", queue):
        resp = client.post("/guilds/add", json={"url": "https://www.warcraftlogs.com/reports/" + "PAST" * 4 + "#fight=3"})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["new"] and data["queued"] == 0 and data["label"] == "Rival"
    g = guilds.get(data["guild"])
    assert (g.wcl_id, g.server, g.region, g.zone_id) == (42, "Kazzak", "eu", 46)
    assert guilds.current_id() == g.id and g.db_path.exists()
    queue.enqueue.assert_not_called()   # the officer picks the logs on the Ingest page (owner, 2026-12-24)

    # The same guild again: switched to, not added twice, and still nothing queued.
    guilds.select("main")
    with patch("app.services.guild_logs.report_guild", return_value=_report_info()), \
         patch("app.routers.guilds.import_queue", queue):
        data = client.post("/guilds/add", json={"url": "NEWW" * 4}).json()
    assert not data["new"] and data["guild"] == g.id and guilds.current_id() == g.id and data["queued"] == 0
    assert len(guilds.all_guilds()) == 2
    queue.enqueue.assert_not_called()


def test_add_guild_from_its_page_on_warcraft_logs(client):
    """The address of a guild's page there (…/guild/id/<n>) adds the guild too, with no log at hand."""
    page = {"id": 42, "name": "Rival", "server": {"name": "Kazzak", "slug": "kazzak", "region": {"slug": "EU"}}}
    with patch("app.services.guild_logs.report_guild") as by_log, \
         patch("app.services.guild_logs.guild_from_url", return_value={"guild": page}) as by_page, \
         patch("app.routers.guilds.import_queue") as queue:
        resp = client.post("/guilds/add", json={"url": "https://www.warcraftlogs.com/guild/id/584911"})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["new"] and data["queued"] == 0 and data["label"] == "Rival"
    g = guilds.get(data["guild"])
    assert (g.wcl_id, g.server, g.region, g.zone_id) == (42, "Kazzak", "eu", None)
    assert guilds.current_id() == g.id and g.db_path.exists()
    by_log.assert_not_called()
    by_page.assert_called_once()
    queue.enqueue.assert_not_called()

    # No guild with that id.
    with patch("app.services.guild_logs.guild_from_url", return_value={"guild": None}):
        resp = client.post("/guilds/add", json={"url": "https://www.warcraftlogs.com/guild/id/999999999"})
    assert resp.status_code == 404 and "no guild" in resp.json()["detail"]
    # A guild named in the address, not its id, is not understood: neither a log nor a guild page.
    assert client.post("/guilds/add", json={"url": "https://www.warcraftlogs.com/guild/eu/kazzak/rival"}).status_code == 400


def test_add_guild_refuses_a_personal_log(client):
    info = {**_report_info(), "guild": None}
    with patch("app.services.guild_logs.report_guild", return_value=info):
        resp = client.post("/guilds/add", json={"url": "PERS" * 4})
    assert resp.status_code == 400 and "personal log" in resp.json()["detail"]
    assert client.post("/guilds/add", json={"url": "not a log"}).status_code == 400


def test_switch_and_delete(client):
    from app.db_setup import prepare_guild
    g = guilds.add("Rival", wcl_id=42)
    prepare_guild(g.id)
    assert client.post("/guilds/select", json={"id": g.id}).json() == {"ok": True}
    context = client.get("/api/context").json()
    assert context["guild"] == {"id": g.id, "label": "Rival"}                  # the dropdown shows the guild switched to
    assert [one["label"] for one in context["guilds"]] == ["Testguild", "Rival"]   # and lists both to switch or delete
    assert client.post("/guilds/select", json={"id": "nope"}).status_code == 404
    assert client.post("/guilds/nope/delete").status_code == 404
    assert client.post(f"/guilds/{g.id}/delete").json() == {"ok": True, "warning": None}
    assert guilds.get(g.id) is None and not g.folder.exists()
    assert guilds.current_id() == "main"


def test_renames_are_per_guild(client):
    from app.database import session_for
    from app.db_setup import prepare_guild
    from app.models import Raider
    g = guilds.add("Rival", wcl_id=42)
    prepare_guild(g.id)
    guilds.select(g.id)
    with session_for(g.id) as db:
        db.add_all([Raider(name="Oldname"), Raider(name="Newname")])
        db.commit()
    assert client.post("/guilds/renames", json={"old_name": "Oldname", "new_name": "Newname"}).json() == {
        "renames": [{"old_name": "Oldname", "new_name": "Newname"}]}
    with session_for(g.id) as db:
        assert [r.name for r in db.query(Raider)] == ["Newname"]   # merged straight away
    assert client.post("/guilds/renames", json={"old_name": "X", "new_name": "x"}).status_code == 400
    assert client.post("/guilds/renames/remove", json={"old_name": "Oldname"}).json() == {"renames": []}
