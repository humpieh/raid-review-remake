"""Desktop entry point: runs the app in a native window instead of a browser.

The FastAPI server still runs, but only on a loopback port that the window
talks to — nothing is exposed and no browser is involved. The port is fixed
(settings.port) because Warcraft Logs sign-in redirects back to it.
"""
import ctypes
import logging
import socket
import threading
import time
import webbrowser
import winreg

from urllib.parse import urlparse

import uvicorn
import webview

from app.config import DATA_DIR, PROJECT_DIR, settings
from app.dependencies import front_path
from app.services import wcl_auth

# Floating button injected into external pages (e.g. warcraftlogs.com) — the window
# has no address bar or back button, so this is the way home.
_BACK_BUTTON_JS = """
(function () {
  if (document.getElementById('rr-back-home')) return;
  const a = document.createElement('a');
  a.id = 'rr-back-home';
  a.href = '%s';
  a.textContent = '\\u2190 Back to Raid Review';
  a.style.cssText = 'position:fixed;left:16px;bottom:16px;z-index:2147483647;padding:8px 14px;' +
    'background:#212529;color:#fff;border-radius:6px;font:600 14px system-ui,sans-serif;' +
    'text-decoration:none;box-shadow:0 2px 8px rgba(0,0,0,.4)';
  document.body.appendChild(a);
})();
"""

# WCL pages that are part of logging in / approving — never redirect away from these.
_WCL_AUTH_PATHS = ("/oauth", "/login", "/auth", "/register", "/logout", "/password")


def _on_page_loaded(window: webview.Window, base: str) -> None:
    url = urlparse(window.get_current_url() or "")
    if url.hostname in ("127.0.0.1", "localhost"):
        return
    host = url.hostname or ""
    if (wcl_auth.signin_pending and (host == "warcraftlogs.com" or host.endswith(".warcraftlogs.com"))
            and not url.path.startswith(_WCL_AUTH_PATHS)):
        # Logged in, but WCL dropped us on a normal page — resume at the approval step.
        window.load_url(f"{base}/auth/wcl/login")
        return
    window.evaluate_js(_BACK_BUTTON_JS % (base + front_path()))

logging.basicConfig(
    filename=DATA_DIR / "app.log",
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)


_WEBVIEW2_CLIENT = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
_WEBVIEW2_KEYS = ((winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\" + _WEBVIEW2_CLIENT),
                  (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\" + _WEBVIEW2_CLIENT),
                  (winreg.HKEY_CURRENT_USER, "SOFTWARE\\" + _WEBVIEW2_CLIENT))


def _has_webview2() -> bool:
    """Microsoft's documented check: the runtime's 'pv' value is set and not 0.0.0.0."""
    for root, key in _WEBVIEW2_KEYS:
        try:
            with winreg.OpenKey(root, key) as k:
                version = winreg.QueryValueEx(k, "pv")[0]
        except OSError:
            continue
        if version and version != "0.0.0.0":
            return True
    return False


def _port_in_use(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def main() -> None:
    if not (PROJECT_DIR / "web" / "dist" / "raid-review-web" / "browser" / "index.html").is_file():
        ctypes.windll.user32.MessageBoxW(
            None, "Raid Review's pages are not built on this computer.\n\nIn the repository, run:\n"
                  "  cd web\n  npm install\n  npm run build\n\nthen start Raid Review again.", "Raid Review", 0x40)
        return
    if not _has_webview2():
        answer = ctypes.windll.user32.MessageBoxW(
            None, "Raid Review needs the Microsoft Edge WebView2 Runtime, which is missing on this computer.\n\n"
                  "Open Microsoft's download page now? (Install the \"Evergreen Bootstrapper\", then start Raid "
                  "Review again.)", "Raid Review", 0x34)   # MB_YESNO | MB_ICONWARNING
        if answer == 6:   # IDYES
            webbrowser.open("https://developer.microsoft.com/microsoft-edge/webview2/")
        return
    port = settings.port
    if _port_in_use(port):
        ctypes.windll.user32.MessageBoxW(
            None, f"Raid Review is already running (port {port} is in use).", "Raid Review", 0x40)
        return
    server = uvicorn.Server(uvicorn.Config("app.main:app", host="127.0.0.1", port=port, log_config=None))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    # Wait for startup (runs DB migrations) before showing the window.
    while not server.started:
        if not thread.is_alive():
            raise SystemExit(f"Server failed to start — see {DATA_DIR / 'app.log'}")
        time.sleep(0.05)

    base = f"http://127.0.0.1:{port}"
    window = webview.create_window("Raid Review", f"{base}{front_path()}", width=1400, height=900, min_size=(900, 600))
    window.events.loaded += lambda: _on_page_loaded(window, base)
    # Non-private mode + a fixed storage folder keeps the warcraftlogs.com login across launches.
    webview.start(private_mode=False, storage_path=str(DATA_DIR / "webview"))

    server.should_exit = True
    thread.join(timeout=5)


if __name__ == "__main__":
    main()
