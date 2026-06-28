"""App shell: run the FastAPI backend and show the React UI.

``run_desktop()`` opens a native window via pywebview (Edge WebView2 on Windows)
and falls back to the default browser if pywebview is unavailable. ``serve()``
just runs the server (optionally opening a browser tab).
"""
from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

from . import paths
from .util import get_logger

log = get_logger("notes_taker.desktop")

# Chromium-family browsers that support `--app=` window mode (a dedicated,
# frameless window without tabs/address bar), in preference order. Used on Linux
# so the browser-served UI still looks like a standalone app.
_APP_BROWSERS = (
    "google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
    "brave-browser", "microsoft-edge", "microsoft-edge-stable",
)

# macOS installs browsers as .app bundles that aren't on PATH, so reference the
# executables inside them directly. Same `--app` window behavior as on Linux.
_MAC_APP_BROWSERS = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
)


def _open_app_window(url: str) -> bool:
    """Open `url` in a Chromium-family browser's ``--app`` mode: a dedicated,
    frameless window (no tabs/address bar) that looks like a standalone app.

    Returns False if no suitable browser is found (so the caller can fall back to
    a normal browser tab). Override the browser with ``NOTES_TAKER_BROWSER``.
    """
    candidates = []
    override = os.environ.get("NOTES_TAKER_BROWSER")
    if override:
        candidates.append(override)
    candidates.extend(_APP_BROWSERS)
    if sys.platform == "darwin":
        candidates.extend(_MAC_APP_BROWSERS)

    # A dedicated, lightweight browser profile: Chrome reuses the *last* window
    # geometry of a profile, so with the user's normal profile --window-size is
    # usually ignored. An app-specific profile makes the 1280x720 (16:9) size
    # stick and keeps the app window separate from the user's browsing.
    # --no-first-run / --no-default-browser-check: skip Chrome's first-run nags.
    # --password-store=basic: don't touch the system keyring (gnome-keyring /
    #   kwallet), which on Linux pops an "unlock keyring" dialog over the app.
    args_extra = [
        f"--app={url}", "--new-window", "--window-size=1280,720",
        "--no-first-run", "--no-default-browser-check",
        "--password-store=basic",
    ]
    try:
        profile_dir = paths.DATA / "browser-profile"
        profile_dir.mkdir(parents=True, exist_ok=True)
        args_extra.append(f"--user-data-dir={profile_dir}")
        # Disable the password manager / "Save password?" bubble and autofill so
        # the app window doesn't nag (it's a local app, not a website to log in to).
        _harden_chrome_profile(profile_dir)
    except Exception:
        pass  # fall back to the default profile (size may not be honored)

    for name in candidates:
        exe = name if os.path.isabs(name) else shutil.which(name)
        if not exe or not os.path.exists(exe):
            continue
        try:
            subprocess.Popen(
                [exe, *args_extra],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            log.info("Opened NotesTaker in an app window via %s", exe)
            return True
        except Exception as exc:
            log.warning("Could not launch %s in app mode (%s).", exe, exc)
    return False


def _deep_update(dst: dict, src: dict) -> None:
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _deep_update(dst[k], v)
        else:
            dst[k] = v


def _harden_chrome_profile(profile_dir) -> None:
    """Turn off Chrome's password manager / autofill prompts for the app profile.

    Merges the settings into ``<profile>/Default/Preferences`` so existing state
    (e.g. the app window's saved geometry) is preserved. Chrome reads these at
    startup, so the "Save password?" bubble and password manager stay disabled.
    """
    import json
    try:
        default_dir = profile_dir / "Default"
        default_dir.mkdir(parents=True, exist_ok=True)
        prefs_path = default_dir / "Preferences"
        try:
            prefs = json.loads(prefs_path.read_text(encoding="utf-8"))
            if not isinstance(prefs, dict):
                prefs = {}
        except (OSError, ValueError):
            prefs = {}
        _deep_update(prefs, {
            "credentials_enable_service": False,
            "credentials_enable_autosignin": False,
            "profile": {"password_manager_enabled": False},
            "autofill": {"credit_card_enabled": False, "profile_enabled": False},
        })
        prefs_path.write_text(json.dumps(prefs), encoding="utf-8")
    except Exception as exc:
        log.warning("Could not harden Chrome profile prefs (%s).", exc)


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
                # Prefer a dedicated app window (Chromium --app); fall back to a
                # normal browser tab if no Chromium-family browser is available.
                if not _open_app_window(url):
                    webbrowser.open(url)
        threading.Thread(target=opener, daemon=True).start()
    log.info("Serving NotesTaker at %s", url)
    server.run()


def _try_native_window(url: str, server) -> bool:
    """Open a native pywebview window. Returns False if no backend is available
    (e.g. Linux without GTK/WebKit), so the caller can fall back to a browser."""
    try:
        import webview
    except Exception as exc:
        log.warning("Native window backend unavailable (%s).", exc)
        return False
    try:
        icon = paths.asset_path("notes-taker.ico")
        webview.create_window(
            "NotesTaker", url, width=1060, height=780, min_size=(900, 640),
            background_color="#0b0b0d",
        )
        if icon.exists():
            try:
                webview.start(icon=str(icon))   # icon kwarg: Windows EdgeChromium
            except TypeError:
                webview.start()
        else:
            webview.start()
        server.should_exit = True
        return True
    except Exception as exc:
        log.warning("Could not open a native window (%s); using the browser.", exc)
        return False


def run_desktop(port: int | None = None) -> None:
    port = port or _free_port()
    server = _make_server(port)
    thread = threading.Thread(target=server.run, name="nt-uvicorn", daemon=True)
    thread.start()

    url = f"http://127.0.0.1:{port}"
    if not _wait_health(port):
        log.error("Backend did not start in time")

    if _try_native_window(url, server):
        return

    log.info("Opening NotesTaker in your browser: %s", url)
    webbrowser.open(url)
    try:
        thread.join()
    except KeyboardInterrupt:
        pass


def main() -> None:
    run_desktop()
