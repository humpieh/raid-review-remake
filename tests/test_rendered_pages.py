"""The pages the server still renders itself (app/templating.py): the welcome page, and on the hosted site the
sign-in, setup and password-change pages. Their inline scripts run in no other test, and one that does not parse
stops whole: on 31 December 2026 the welcome page's lost a single line and neither of its forms did anything. So
every inline script is parsed with Node, when Node is installed. How the pages look is checked by eye, in a
browser (AGENTS.md, Live browser verification)."""
import re
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from app.main import app
from app.templating import templates

NODE = shutil.which("node")
INLINE_SCRIPT = r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>"      # a script's own body: no src, from <script> to </script>
SIGN_IN_PAGES = [
    ("auth_login.html", {"error": "Unknown name or password.", "next": "/live/"}),
    ("auth_password.html", {"error": None, "forced": True}),
    ("auth_setup.html", {"error": None, "username": ""}),
]


def inline_scripts(html: str) -> list[str]:
    return [body for body in re.findall(INLINE_SCRIPT, html, re.S) if body.strip()]


def assert_scripts_parse(html: str, folder) -> None:
    scripts = inline_scripts(html)
    assert scripts, "no inline script found: the pattern no longer matches the pages"
    for number, body in enumerate(scripts):
        # Named .cjs so that Node reads it as a classic script, as a browser's <script> does: in a bare .js file
        # Node takes a top-level await for a module's, and accepts it.
        path = folder / f"script-{number}.cjs"
        path.write_text(body, encoding="utf-8")
        checked = subprocess.run([NODE, "--check", str(path)], capture_output=True, encoding="utf-8")
        assert checked.returncode == 0, f"inline script {number} does not parse:\n{checked.stderr}"


@pytest.mark.skipif(not NODE, reason="Node.js is not installed")
def test_the_welcome_pages_scripts_parse(registry, monkeypatch, tmp_path):
    """As on a fresh install: no guild is tracked, so the welcome page is the way in; with a client saved it
    shows its second step, the guild form, too (app/routers/guilds.py)."""
    from app.config import settings
    monkeypatch.setattr(settings, "wcl_client_id", "id")
    monkeypatch.setattr(settings, "wcl_client_secret", "secret")
    registry.unlink()
    page = TestClient(app).get("/welcome")
    assert page.status_code == 200 and "Welcome to Raid Review" in page.text and "Add guild" in page.text
    assert_scripts_parse(page.text, tmp_path)


@pytest.mark.skipif(not NODE, reason="Node.js is not installed")
@pytest.mark.parametrize("name, context", SIGN_IN_PAGES)
def test_the_sign_in_pages_scripts_parse(name, context, tmp_path):
    """Rendered as their routes render them (app/routers/auth.py): the desktop app redirects away from them."""
    scope = {"type": "http", "method": "GET", "path": "/", "headers": [], "query_string": b"", "scheme": "http",
             "server": ("testserver", 80), "client": ("testclient", 1), "root_path": "", "app": app, "router": app.router}
    page = templates.TemplateResponse(Request(scope), name, context)
    assert_scripts_parse(page.body.decode(), tmp_path)
