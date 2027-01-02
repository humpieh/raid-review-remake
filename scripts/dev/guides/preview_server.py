"""A stand-in for the site on this computer, for taking the guides' pictures: the built Angular app, with every
question answered from files (docs/guides.md, "Taking the pictures").

    uv run python scripts/dev/guides/preview_fixtures.py      once: writes the made-up guild's answers
    uv run python scripts/dev/guides/preview_server.py        serves the built app on http://127.0.0.1:8765/live/

Build the app first (cd web; npm run build). The guild is invented (preview_fixtures.py): nothing real is shown,
and nothing is asked of the real site or of Warcraft Logs.

Answers: <work>/fixtures/<state>/<METHOD>__<path, slashes as underscores>.json, where <work> is the folder
raid-review-guides-preview in the system's temp folder. A list in that file gives one answer per request, the last
one repeating, counted per page: each page that opens is given its own mark, so a page that is merely open (a tab
of the owner's, asking the queue every few seconds) cannot take the answers a captured page is waiting for. A file of the same name ending in .delay holds the seconds to wait first. A question with a query
gets its own file when one exists: GET__wcl_reports__refresh_true.json.
Switch the state: http://127.0.0.1:8765/__state?name=<state>  (it starts that state's answers over)
The request log: /__log  (clear: /__log?clear=1).  The audit scripts of scripts/dev are served under /dev/.
The page takes the zoom it is to be shown at: /live/?zoom=1.37#/ingest  (capture_pictures.py uses it).
The page is served with the desktop mark, so the app registers no service worker here, and with the cookie
question answered beforehand (a new browser profile would show the notice over the page).
"""

import json
import pathlib
import re
import tempfile
import threading
import time
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DIST = ROOT / "web" / "dist" / "raid-review-web" / "browser"
STATIC = ROOT / "app" / "static"
WORK = pathlib.Path(tempfile.gettempdir()) / "raid-review-guides-preview"
FIXTURES = WORK / "fixtures"
STATE_FILE = WORK / "state.txt"
LOG_FILE = WORK / "requests.log"
PORT = 8765
TYPES = {
    ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8", ".json": "application/json", ".webmanifest": "application/manifest+json",
    ".png": "image/png", ".ico": "image/x-icon", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".webp": "image/webp",
    ".txt": "text/plain; charset=utf-8",
}
# What a service worker already stored by an earlier visit is told: unregister and leave.
LEAVE = ("self.addEventListener('install',function(){self.skipWaiting()});"
         "self.addEventListener('activate',function(event){event.waitUntil(self.registration.unregister()"
         ".then(function(){return self.clients.claim()}))});")
LOCK = threading.Lock()
SEEN = {}
STATE = ""
CLIENT_COOKIE = "rr_preview_client"


def states():
    return sorted(p.name for p in FIXTURES.iterdir() if p.is_dir()) if FIXTURES.is_dir() else []


def current_state():
    with LOCK:
        return STATE


def set_state(name):
    """Shows another state, and starts its answers over: a list's first answer is given again."""
    global STATE, SEEN
    with LOCK:
        if name not in states():
            raise ValueError("no state named " + name)
        STATE = name
        SEEN = {}
        WORK.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(name, encoding="utf-8")


def note(line):
    with LOCK:
        with LOG_FILE.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")


def slug(path):
    return path.strip("/").replace("/", "_")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _send(self, status, body, kind, headers=()):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def client(self):
        """The mark a page was served with: its turns in an answer list are counted apart from every other page's."""
        for part in (self.headers.get("Cookie") or "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == CLIENT_COOKIE:
                return value
        return ""

    def _json(self, status, data):
        self._send(status, json.dumps(data).encode("utf-8"), "application/json")

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def _file(self, base, relative):
        target = (base / relative).resolve()
        if base.resolve() not in target.parents or not target.is_file():
            return self._send(404, b"not found", "text/plain; charset=utf-8")
        self._send(200, target.read_bytes(), TYPES.get(target.suffix.lower(), "application/octet-stream"))

    def _handle(self, method):
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)

        if path == "/__state":
            name = (query.get("name") or [""])[0]
            try:
                set_state(name or (STATE_FILE.read_text(encoding="utf-8").strip() if STATE_FILE.exists() else "new"))
            except ValueError as error:
                return self._json(404, {"detail": str(error), "states": states()})
            return self._json(200, {"state": current_state(), "states": states()})
        if path == "/__log":
            if query.get("clear"):
                LOG_FILE.write_text("", encoding="utf-8")
            return self._send(200, LOG_FILE.read_text(encoding="utf-8").encode("utf-8") if LOG_FILE.exists() else b"",
                              "text/plain; charset=utf-8")

        if path == "/live/ngsw-worker.js":
            return self._send(200, LEAVE.encode("utf-8"), "text/javascript; charset=utf-8")
        if path in ("/live", "/live/"):
            if not (DIST / "index.html").is_file():
                return self._send(503, b"Build the app first: cd web; npm run build", "text/plain; charset=utf-8")
            page = (DIST / "index.html").read_text(encoding="utf-8")
            # The cookie question is answered beforehand: a new browser profile would show the notice over the page.
            head = ('<head>\n<meta name="raid-review-desktop" content="1">\n'
                    '<script>try{localStorage.setItem("rr-cookie-choice","necessary")}catch(e){}</script>')
            zoom = (query.get("zoom") or [""])[0]
            if re.fullmatch(r"\d+(\.\d+)?", zoom):
                head += ('\n<script>document.addEventListener("DOMContentLoaded",function()'
                         '{document.body.style.zoom="' + zoom + '";});</script>')
            page = page.replace("<head>", head, 1)
            return self._send(200, page.encode("utf-8"), "text/html; charset=utf-8",
                              [("Set-Cookie", f"{CLIENT_COOKIE}={uuid.uuid4().hex}; Path=/; SameSite=Lax")])
        if path.startswith("/live/"):
            relative = path[len("/live/"):]
            return self._file(DIST, relative) if relative else self._send(404, b"not found", "text/plain; charset=utf-8")
        if path.startswith("/static/"):
            return self._file(STATIC, path[len("/static/"):])
        if path.startswith("/dev/"):
            return self._file(HERE.parent, path[len("/dev/"):])
        if path.startswith(("/guides/", "/icons/")) or path in ("/favicon.ico", "/manifest.webmanifest", "/3rdpartylicenses.txt"):
            return self._file(DIST, path.strip("/"))

        state = current_state() or "new"
        folder = FIXTURES / state
        file = folder / f"{method}__{slug(path)}.json"
        for key, values in query.items():
            specific = folder / f"{method}__{slug(path)}__{key}_{values[0]}.json"
            if specific.is_file():
                file = specific
                break
        if not file.is_file():
            note(f"{state}  {method} {path}  ->  404, no fixture {file.name}")
            return self._json(404, {"detail": f"No fixture for {method} {path}"})
        data = json.loads(file.read_text(encoding="utf-8"))
        delay = file.with_suffix(".delay")
        if delay.is_file():
            time.sleep(float(delay.read_text(encoding="utf-8").strip() or 0))
        if isinstance(data, list):
            with LOCK:
                key = (self.client(), file.name)
                index = SEEN.get(key, 0)
                SEEN[key] = index + 1
            data = data[min(index, len(data) - 1)]
        note(f"{state}  {method} {path}  ->  {file.name}")
        self._json(200, data)


if __name__ == "__main__":
    if not FIXTURES.is_dir():
        raise SystemExit("No answers yet: run  uv run python scripts/dev/guides/preview_fixtures.py  first")
    if STATE_FILE.exists():
        set_state(STATE_FILE.read_text(encoding="utf-8").strip())
    print(f"serving {DIST} on http://127.0.0.1:{PORT}/live/   states: {', '.join(states())}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
