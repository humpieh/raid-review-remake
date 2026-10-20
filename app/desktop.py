"""Desktop entry point: runs the app in a native window instead of a browser.

The FastAPI server still runs, but only on a random loopback port that the
window talks to — nothing is exposed and no browser is involved.
"""
import logging
import socket
import threading
import time

import uvicorn
import webview

from app.config import DATA_DIR

logging.basicConfig(
    filename=DATA_DIR / "app.log",
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main() -> None:
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config("app.main:app", host="127.0.0.1", port=port, log_config=None))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    # Wait for startup (runs DB migrations) before showing the window.
    while not server.started:
        if not thread.is_alive():
            raise SystemExit(f"Server failed to start — see {DATA_DIR / 'app.log'}")
        time.sleep(0.05)

    webview.create_window("Raid Review", f"http://127.0.0.1:{port}/dashboard", width=1400, height=900, min_size=(900, 600))
    webview.start()

    server.should_exit = True
    thread.join(timeout=5)


if __name__ == "__main__":
    main()
