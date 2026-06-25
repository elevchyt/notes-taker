"""App shell: run the FastAPI backend and show the React UI.

``run_desktop()`` opens a native window via pywebview (Edge WebView2 on Windows)
and falls back to the default browser if pywebview is unavailable. ``serve()``
just runs the server (optionally opening a browser tab).
"""
from __future__ import annotations

import socket
import threading
import time
import urllib.request
import webbrowser

from . import paths
from .util import get_logger

log = get_logger("note_taker.desktop")


def _free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _wait_health(port: int, timeout: float = 25.0) -> bool:
    deadline = time.time() + timeout
    url = f"http://127.0.0.1:{port}/api/health"
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.2)
    return False


def _make_server(port: int):
    import uvicorn
    from .server import app
    # log_config=None + access_log=False: don't let uvicorn install stdout/stderr
    # stream handlers, which are None in a windowed exe and would crash on write.
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning",
                            log_config=None, access_log=False)
    return uvicorn.Server(config)


def serve(port: int | None = None, open_browser: bool = False) -> None:
    port = port or _free_port()
    server = _make_server(port)
    url = f"http://127.0.0.1:{port}"
    if open_browser:
        def opener():
            if _wait_health(port):
                webbrowser.open(url)
        threading.Thread(target=opener, daemon=True).start()
    log.info("Serving Note Taker at %s", url)
    server.run()


def run_desktop(port: int | None = None) -> None:
    port = port or _free_port()
    server = _make_server(port)
    thread = threading.Thread(target=server.run, name="nt-uvicorn", daemon=True)
    thread.start()

    url = f"http://127.0.0.1:{port}"
    if not _wait_health(port):
        log.error("Backend did not start in time")

    try:
        import webview
    except Exception as exc:
        log.warning("pywebview unavailable (%s); opening in browser instead.", exc)
        webbrowser.open(url)
        try:
            thread.join()
        except KeyboardInterrupt:
            pass
        return

    icon = paths.asset_path("note-taker.ico")
    webview.create_window(
        "Note Taker", url, width=1060, height=780, min_size=(900, 640),
        background_color="#0b0b0d",
    )
    kwargs = {}
    if icon.exists():
        # Supported on the Windows EdgeChromium backend.
        kwargs["icon"] = str(icon)
    try:
        webview.start(**kwargs)
    except TypeError:
        webview.start()
    finally:
        server.should_exit = True


def main() -> None:
    run_desktop()
