"""The desktop app's own wiring of the Angular app (app/main.py, app/desktop.py): the app as it is served in the
desktop mode, and the way a service worker registered by an earlier build is retired. These need the built app
(web/dist); without it they are skipped."""
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

from app.config import PROJECT_DIR
from app.main import _WORKER_THAT_LEAVES, app

BUILD = PROJECT_DIR / "web" / "dist" / "raid-review-web" / "browser"
needs_build = pytest.mark.skipif(not (BUILD / "index.html").is_file(),
                                 reason="the Angular app isn't built (cd web; npm run build)")
node = shutil.which("node")


@needs_build
def test_the_desktop_app_serves_the_app_fresh_and_marked():
    client = TestClient(app)
    answer = client.get("/live/")
    assert answer.status_code == 200 and "<app-root" in answer.text
    assert answer.headers["cache-control"] == "no-cache"          # the window asks for the page every time
    # The mark the app reads when it starts (web/src/app/core/service-worker.ts): there it registers no service
    # worker and removes one that an earlier build left.
    assert '<meta name="raid-review-desktop" content="1">' in answer.text and answer.text.index("<head>") < (
        answer.text.index('name="raid-review-desktop"')) < answer.text.index("<app-root")
    assert client.get("/live", follow_redirects=False).headers["location"] == "/live/"


@needs_build
def test_the_desktop_app_answers_the_workers_address_with_a_worker_that_leaves():
    """A registered service worker is replaced only by a script at its own address. Until 31 December 2026 the
    desktop app registered the real one, which went on serving the app shell it had cached; this script takes its
    place: it clears the caches, unregisters itself, and loads the pages it served again."""
    answer = TestClient(app).get("/live/ngsw-worker.js")
    assert answer.status_code == 200
    assert answer.headers["content-type"].startswith("text/javascript") and answer.headers["cache-control"] == "no-cache"
    for line in ("caches.delete(key)", "page.navigate(page.url)", "self.registration.unregister()"):
        assert line in answer.text
    # In that order: the caches while the worker is sure to run (it is stopped once its registration is gone),
    # the registration next, the pages last.
    assert answer.text.index("caches.delete(key)") < answer.text.index("self.registration.unregister()") < (
        answer.text.index("page.navigate(page.url)"))
    assert len(answer.text) < 2_000                                   # nothing of the real worker (some 84 KB)


@pytest.mark.skipif(not node, reason="Node.js is not installed")
def test_the_worker_that_leaves_is_well_formed(tmp_path):
    script = tmp_path / "worker.cjs"                                  # read as a classic script, as a worker is
    script.write_text(_WORKER_THAT_LEAVES, encoding="utf-8")
    checked = subprocess.run([node, "--check", str(script)], capture_output=True, encoding="utf-8")
    assert checked.returncode == 0, checked.stderr
