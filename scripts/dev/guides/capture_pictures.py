"""Captures the guides' pictures with the computer's own Chrome or Edge, and cuts them.

    uv run --with pillow --with websocket-client python scripts/dev/guides/capture_pictures.py scripts/dev/guides/shots/ingest.json

The preview server must be running (preview_server.py) and the app built. Numbers after the file limit the run to
the pictures whose names start so (03, 07): to take one again. The file names each scene:

    {"state": "new", "page": "/ingest", "zoom": 1.1561, "window": [1633, 1246], "until": "Import Mythic logs",
     "box": [0, 0, 1600, 1019], "dest": "web/public/guides/ingest/01-the-page-as-it-opens.webp"}

The preview's state; the app's page (what stands after the #); the page's zoom; the browser window in px (optional,
1936 by 1246 by default); a text the page must show before the capture (`until`), and one it must have stopped
showing (`gone`, optional); and where the picture goes, from the repository's root.

The box is either given (`box`, in the page's px at that zoom: markers.js finds one by hand in a browser window of
the same size) or found: `around` names the elements (selectors) the box is grown around, `from` a point to include,
`pad` the px around them and `padBottom` another number at the bottom, `rightEl` an element whose right edge the box
reaches, and `extraRight` px more on the right (room for a close-up's circles). `marks` are circles to place: `n`,
and what each one points at (markers.js, beside this file, says how: `sel`, `at`, `text`, `all`, `index`, `dy`). The
tool prints every circle's place as a share of the box (a box that is given counts as it is), for the guide file's
markers:

    {"state": "start", "page": "/dashboard", "zoom": 1.1561, "window": [1633, 1246], "until": "Raid nights",
     "box": [0, 0, 1600, 1246], "marks": [{"n": 1, "sel": ".rr-guild-toggle", "at": "gutter"}],
     "dest": "web/public/guides/start/01-the-site-as-it-opens.webp"}

Every scene is taken twice, so that no screen has to shrink the picture (a browser softens whatever it shrinks): the
picture itself, one px per page px, under the name given; and one with two px per page px under the same name with
@2x, which browsers pick on a screen with dense pixels (the guide's srcset). Keep the picture's own width within the
reading width (docs/guides.md) and it stands pixel for pixel.

The browser opens no window and is spoken to through its DevTools protocol, the way Chrome DevTools MCP does it: a
picture is taken when its page shows what it is there for, not after a fixed time (the command line's own screenshot
fires on a clock, and gave empty pages here).
"""

import base64
import io
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

from PIL import Image

try:
    import websocket
except ImportError:  # the first line of this docstring brings it
    raise SystemExit("websocket-client is missing: run this as the docstring says, with  uv run --with …")

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASE = "http://127.0.0.1:8765"
WINDOW = (1936, 1246)
SCALES = (1, 2)
READY_SECONDS = 40
SETTLE_MS = 1500
ATTEMPTS = 3
CHROME = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
)
EDGE = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
)
MARKERS = HERE / "markers.js"  # the hand-placing tool; evaluated in the page for `around` and `marks`


def browser():
    """The computer's Chrome, else its Edge (Chrome's headless mode loads nothing beside the page asked for)."""
    for group in (CHROME, EDGE):
        for place in group:
            if pathlib.Path(place).is_file():
                return pathlib.Path(place)
    for name in ("chrome", "google-chrome", "chromium", "msedge", "microsoft-edge"):
        found = shutil.which(name)
        if found:
            return pathlib.Path(found)
    raise SystemExit("No Chrome or Edge found.")


class Tab:
    """A browser tab, spoken to through the DevTools protocol."""

    def __init__(self, address):
        self.socket = websocket.create_connection(address, suppress_origin=True, timeout=120)
        self.number = 0

    def call(self, method, **params):
        self.number += 1
        self.socket.send(json.dumps({"id": self.number, "method": method, "params": params}))
        while True:
            answer = json.loads(self.socket.recv())
            if answer.get("id") != self.number:
                continue  # something the page reported meanwhile
            if "error" in answer:
                raise RuntimeError(f"{method}: {answer['error']}")
            return answer.get("result", {})

    def value(self, expression, default=None):
        """What a JavaScript expression comes to; `default` while the page is between two documents."""
        try:
            answer = self.call("Runtime.evaluate", expression=expression, returnByValue=True)
        except RuntimeError:
            return default
        return answer.get("result", {}).get("value", default)

    def shows(self, text):
        """Whether the page's visible text holds `text`."""
        return self.value(f"document.body ? document.body.innerText.indexOf({json.dumps(text)}) >= 0 : false") is True


def stop(process, profile):
    """The browser stopped and its profile removed. A browser that was just killed lets go of its files a moment
    later, so the removal is tried a few times; what still cannot go is removed at the next start (launch)."""
    try:
        process.kill()
        process.wait(timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        pass
    for _ in range(6):
        shutil.rmtree(profile, ignore_errors=True)
        if not pathlib.Path(profile).exists():
            return
        time.sleep(0.5)


def launch():
    """The browser, with a throwaway profile and no window. Answers its tab and what to stop and remove afterwards."""
    for old in pathlib.Path(tempfile.gettempdir()).glob("raid-review-guide-*"):
        shutil.rmtree(old, ignore_errors=True)  # one that an earlier run could not remove: no browser holds it now
    profile = tempfile.mkdtemp(prefix="raid-review-guide-")
    process = subprocess.Popen(
        [
            str(browser()), "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
            "--disable-extensions", "--hide-scrollbars", "--remote-debugging-port=0", f"--user-data-dir={profile}",
            f"--window-size={WINDOW[0]},{WINDOW[1]}", "about:blank",
        ],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        port_file = pathlib.Path(profile) / "DevToolsActivePort"
        deadline = time.time() + 30
        port = ""
        while time.time() < deadline and process.poll() is None:
            if port_file.is_file():
                port = port_file.read_text(encoding="utf-8").splitlines()[0].strip()
                if port.isdigit():
                    break
            time.sleep(0.1)
        if not port.isdigit():
            raise SystemExit("The browser did not start with its DevTools port.")
        deadline = time.time() + 30
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=5) as answer:
                    tabs = json.loads(answer.read())
                tab = next((tab for tab in tabs if tab.get("type") == "page"), None)
                if tab:
                    return Tab(tab["webSocketDebuggerUrl"]), process, profile
            except (OSError, ValueError):
                pass
            time.sleep(0.2)
        raise SystemExit("The browser started, but it offers no tab.")
    except BaseException:
        stop(process, profile)
        raise


def capture(tab, job, dest):
    """One scene, in each of SCALES, each tried again when its page never shows what it is there for: another page
    open on the preview (a tab of the owner's) may still have asked for something in between."""
    window = tuple(job.get("window", WINDOW))
    for scale in SCALES:
        target = dest if scale == 1 else dest.with_name(f"{dest.stem}@2x{dest.suffix}")
        for attempt in range(1, ATTEMPTS + 1):
            try:
                take(tab, job, target, scale, window)
                break
            except SystemExit as error:
                if attempt == ATTEMPTS:
                    raise
                print(f"{target.name}: {error} Asking again.")


def placed(tab, job):
    """What markers.js finds in the page for a scene that names `around` or `marks`: the box grown around the scene's
    elements (the page's px at its zoom) and each circle's place as a share of that box. None for other scenes."""
    if not (job.get("around") or job.get("marks")):
        return None
    spec = {
        "crop": job.get("around", []), "from": job.get("from"), "pad": job.get("pad", 12), "marks": job.get("marks", []),
        "padBottom": job.get("padBottom"),
        "rightEl": job.get("rightEl"), "extraRight": job.get("extraRight"),
        # A box given as it is: the circles are counted against it.
        "frame": None if job.get("around") else job.get("box"),
    }
    tab.call("Runtime.evaluate", expression=MARKERS.read_text(encoding="utf-8"))
    answer = tab.value(f"JSON.stringify(window.__cap({json.dumps(spec)}))")
    if not answer:
        raise SystemExit(f"{dest_of(job)}: markers.js found nothing for `around` or `marks`.")
    return json.loads(answer)


def dest_of(job):
    return pathlib.Path(job["dest"]).name


def take(tab, job, dest, scale, window):
    """The preview switched to its state, the page opened and waited for, then the box cut at `scale` px per px."""
    # The page that is open keeps asking the preview, and would take the state's first answers: blank it first.
    tab.call("Page.navigate", url="about:blank")
    tab.call("Emulation.setDeviceMetricsOverride", width=window[0], height=window[1], deviceScaleFactor=scale,
             mobile=False)
    with urllib.request.urlopen(f"{BASE}/__state?name={job['state']}", timeout=10) as answer:
        answer.read()
    before = tab.value("performance.timeOrigin")
    tab.call("Page.navigate", url=f"{BASE}/live/?zoom={job['zoom']}#{job['page']}")
    deadline = time.time() + READY_SECONDS
    while True:
        origin = tab.value("performance.timeOrigin")
        loaded = tab.value("document.readyState === 'complete'")
        if origin not in (None, before) and loaded is True:
            break
        if time.time() > deadline:
            raise SystemExit(f"{dest.name}: the page did not load.")
        time.sleep(0.25)
    while True:
        there = not job.get("until") or tab.shows(job["until"])
        if there and not (job.get("gone") and tab.shows(job["gone"])):
            break
        if time.time() > deadline:
            raise SystemExit(f"{dest.name}: the page never showed “{job.get('until')}”.")
        time.sleep(0.25)
    time.sleep(job.get("settle", SETTLE_MS) / 1000)
    found = placed(tab, job)
    left, top, width, height = found["crop"] if found and job.get("around") else job["box"]
    if found and scale == 1:
        print(f"{dest.name}: box {left} {top} {width} {height}; circles {json.dumps(found['marks'], separators=(',', ':'))}")
    shot = tab.call(
        "Page.captureScreenshot", format="png",
        clip={"x": left, "y": top, "width": width, "height": height, "scale": 1},
    )
    with Image.open(io.BytesIO(base64.b64decode(shot["data"]))) as image:
        cut = image.convert("RGB")
    if cut.size != (width * scale, height * scale):
        raise SystemExit(f"{dest.name}: the capture is {cut.size}, not the box at {scale} px per px")
    dest.parent.mkdir(parents=True, exist_ok=True)
    cut.save(dest, "WEBP", quality=job.get("quality", 82), method=6)
    print(f"{dest.name}: {cut.width}x{cut.height}, {dest.stat().st_size // 1024} kB")


def main(jobs_file: pathlib.Path, numbers=()) -> None:
    """Every scene in the file, or only those whose picture's name starts with one of `numbers`."""
    jobs = json.loads(jobs_file.read_text(encoding="utf-8"))
    if numbers:
        jobs = [job for job in jobs if pathlib.Path(job["dest"]).name.startswith(tuple(numbers))]
    tab, process, profile = launch()
    try:
        for job in jobs:
            place = pathlib.Path(job["dest"])
            capture(tab, job, place if place.is_absolute() else ROOT / place)
    finally:
        stop(process, profile)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    main(pathlib.Path(sys.argv[1]), sys.argv[2:])
