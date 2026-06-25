"""System-tray controller: the on/off toggle for the whole tool.

Left-click the tray icon (or use the menu) to start/stop recording. The icon is
red when idle and green while recording.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path

from . import paths, models
from .config import Config
from .engine import Engine
from .util import get_logger

log = get_logger("note_taker.tray")


def _open_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    try:
        if os.name == "nt":
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except Exception as exc:  # pragma: no cover
        log.error("Could not open folder %s: %s", path, exc)


class TrayApp:
    def __init__(self, config: Config | None = None):
        self.config = config or Config.load()
        self.engine = Engine(self.config)
        self.engine.on_state = self._on_state
        self.icon = None

    # -- icon rendering ----------------------------------------------------
    def _make_image(self, running: bool):
        from PIL import Image, ImageDraw
        size = 64
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        # Outer ring
        d.ellipse((4, 4, size - 4, size - 4), outline=(40, 40, 40, 255), width=3)
        if running:
            d.ellipse((16, 16, size - 16, size - 16), fill=(40, 200, 90, 255))  # green dot
        else:
            d.ellipse((18, 18, size - 18, size - 18), fill=(210, 60, 60, 255))  # red square-ish
        return img

    # -- state -------------------------------------------------------------
    def _status_text(self) -> str:
        if self.engine.is_running and self.engine.session:
            return f"● Recording — {self.engine.session.dir.name}"
        return "○ Idle"

    def _on_state(self, running: bool) -> None:
        if self.icon is not None:
            self.icon.icon = self._make_image(running)
            try:
                self.icon.update_menu()
            except Exception:
                pass

    # -- menu actions (run slow ops off the UI thread) ---------------------
    def _toggle(self, icon, item) -> None:
        def work():
            try:
                if self.engine.is_running:
                    icon.notify("Stopping & summarizing…", "Note Taker")
                    self.engine.stop()
                    icon.notify("Saved transcript + summary.", "Note Taker")
                else:
                    self.engine.start()
                    icon.notify("Recording started.", "Note Taker")
            except Exception as exc:
                log.error("Toggle failed: %s", exc)
                icon.notify(f"Error: {exc}", "Note Taker")
            self._on_state(self.engine.is_running)
        threading.Thread(target=work, daemon=True).start()

    def _set_config(self, dotted: str, value):
        def handler(icon, item):
            self.config.set(dotted, value)
            self.config.save()
            log.info("Set %s = %s", dotted, value)
            try:
                icon.update_menu()
            except Exception:
                pass
        return handler

    def _open_sessions(self, icon, item):
        _open_folder(paths.SESSIONS)

    def _open_install(self, icon, item):
        _open_folder(paths.ROOT)

    def _quit(self, icon, item):
        if self.engine.is_running:
            self.engine.stop()
        icon.stop()

    # -- menu --------------------------------------------------------------
    def _build_menu(self):
        import pystray
        from pystray import MenuItem as Item, Menu

        lang_menu = Menu(
            Item("English (en)", self._set_config("language", "en"),
                 checked=lambda i: self.config.get("language") == "en", radio=True),
            Item("Greek (el)", self._set_config("language", "el"),
                 checked=lambda i: self.config.get("language") == "el", radio=True),
            Item("Auto-detect", self._set_config("language", "auto"),
                 checked=lambda i: self.config.get("language") == "auto", radio=True),
        )

        whisper_items = [
            Item(key, self._set_config("whisper_model", key),
                 checked=(lambda k: (lambda i: self.config.get("whisper_model") == k))(key),
                 radio=True)
            for key in models.WHISPER_MODELS
        ]
        whisper_menu = Menu(*whisper_items)

        summ_menu = Menu(
            *[Item(name, self._set_config("summarizer.backend", name),
                   checked=(lambda n: (lambda i: self.config.get("summarizer.backend") == n))(name),
                   radio=True)
              for name in ("local", "claude", "opencode", "ollama")]
        )

        return Menu(
            Item(lambda i: self._status_text(), None, enabled=False),
            Menu.SEPARATOR,
            Item(lambda i: "Stop recording" if self.engine.is_running else "Start recording",
                 self._toggle, default=True),
            Menu.SEPARATOR,
            Item("Open transcripts folder", self._open_sessions),
            Item("Open install folder", self._open_install),
            Menu.SEPARATOR,
            Item("Language", lang_menu),
            Item("Whisper model", whisper_menu),
            Item("Summarizer", summ_menu),
            Menu.SEPARATOR,
            Item("Quit", self._quit),
        )

    def run(self) -> None:
        try:
            import pystray  # noqa: F401
        except Exception as exc:
            raise RuntimeError(
                "pystray/Pillow are required for the tray UI. Run the installer "
                "or `pip install pystray Pillow`.") from exc
        import pystray
        self.icon = pystray.Icon(
            "note-taker",
            icon=self._make_image(False),
            title="Note Taker",
            menu=self._build_menu(),
        )
        log.info("Tray started. Left-click the icon to start/stop recording.")
        self.icon.run()


def main(config: Config | None = None) -> None:
    TrayApp(config).run()
