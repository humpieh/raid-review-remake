"""The update notice (app/services/updates.py): asks GitHub at most once a day, and the sidebar links to a newer
release."""
import json
import re
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import app as app_pkg
from app.main import app
from app.services import updates


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setattr(updates, "STATE_FILE", tmp_path / "update_check.json")
    monkeypatch.setattr(updates, "_latest", None)
    monkeypatch.setattr(updates, "__version__", "0.1.1")


def _release(tag):
    return SimpleNamespace(raise_for_status=lambda: None,
                           json=lambda: {"tag_name": tag, "html_url": f"https://example.test/releases/{tag}"})


def test_the_version_is_the_same_in_the_app_and_pyproject():
    pyproject = (Path(__file__).parent.parent / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(r'^version = "(.+)"', pyproject, re.M).group(1) == app_pkg.__version__


def test_a_newer_release_is_offered_an_older_or_equal_one_is_not():
    now = datetime(2027, 3, 1, 12)
    for tag, offered in (("v0.2.0", True), ("v0.1.10", True), ("v0.1.1", False), ("v0.1.0", False), ("junk", False)):
        updates.STATE_FILE.unlink(missing_ok=True)
        with patch.object(updates.httpx, "get", return_value=_release(tag)):
            updates.check(now)
        assert bool(updates.available()) is offered, tag
    assert updates.parse_version("v0.1.10") > updates.parse_version("0.1.9")


def test_github_is_asked_at_most_once_a_day():
    now = datetime(2027, 3, 1, 12)
    with patch.object(updates.httpx, "get", return_value=_release("v0.2.0")) as get:
        updates.check(now)
        updates.check(now + timedelta(hours=23))
        assert get.call_count == 1
        assert updates.available()["version"] == "0.2.0"
        updates.check(now + timedelta(hours=25))
        assert get.call_count == 2
    assert json.loads(updates.STATE_FILE.read_text())["url"] == "https://example.test/releases/v0.2.0"


def test_a_failed_check_shows_nothing():
    import httpx
    with patch.object(updates.httpx, "get", side_effect=httpx.ConnectError("offline")):
        updates.check(datetime(2027, 3, 1))
    assert updates.available() is None and not updates.STATE_FILE.exists()


def test_the_sidebar_shows_the_notice_only_when_a_newer_release_exists(db):
    from app.database import get_db
    app.dependency_overrides[get_db] = lambda: db
    try:
        client = TestClient(app)
        assert 'data-ui="update-notice"' not in client.get("/tools").text
        with patch.object(updates.httpx, "get", return_value=_release("v0.2.0")):
            updates.check(datetime(2027, 3, 1))
        page = client.get("/tools").text
    finally:
        app.dependency_overrides.clear()
    assert 'data-ui="update-notice"' in page and "Raid Review 0.2.0" in page
    assert 'href="https://example.test/releases/v0.2.0"' in page


def test_run_from_source_never_checks(monkeypatch):
    monkeypatch.setattr(updates, "FROZEN", False)
    with patch.object(updates.threading, "Thread") as thread:
        updates.start()
    thread.assert_not_called()
