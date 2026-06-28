"""Start-on-login management.

Windows: an HKCU ...\\CurrentVersion\\Run registry value.
macOS:   a ~/Library/LaunchAgents/<label>.plist LaunchAgent.
Linux:   a ~/.config/autostart/notes-taker.desktop entry.

The launch command adapts to how NotesTaker is running (frozen exe, Windows
source via the silent VBS launcher, or a macOS/Linux venv launcher).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from . import paths
from .util import get_logger

log = get_logger("notes_taker.autostart")

_RUN_VALUE = "NotesTaker"
_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _launch_command() -> str:
    """Command line that launches the app at login (quoted for spaces)."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    if os.name == "nt":
        vbs = paths.ROOT / "NotesTaker.vbs"
        if vbs.exists():
            return f'wscript.exe "{vbs}"'
        pyw = paths.venv_python().with_name("pythonw.exe")
        return f'"{pyw}" -m notes_taker desktop'
    # POSIX: prefer the launcher script written by install.sh.
    launcher = paths.ROOT / "notes-taker"
    if launcher.exists():
        return f'"{launcher}"'
    return f'"{sys.executable}" -m notes_taker serve --browser'


# --- Windows ---------------------------------------------------------------
def _win_set(enabled: bool) -> None:
    import winreg
    key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN_KEY)
    try:
        if enabled:
            winreg.SetValueEx(key, _RUN_VALUE, 0, winreg.REG_SZ, _launch_command())
        else:
            try:
                winreg.DeleteValue(key, _RUN_VALUE)
            except FileNotFoundError:
                pass
    finally:
        winreg.CloseKey(key)


def _win_is() -> bool:
    import winreg
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_READ)
    except FileNotFoundError:
        return False
    try:
        winreg.QueryValueEx(key, _RUN_VALUE)
        return True
    except FileNotFoundError:
        return False
    finally:
        winreg.CloseKey(key)


# --- macOS -----------------------------------------------------------------
_MACOS_LABEL = "com.notestaker.autostart"


def _macos_file() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{_MACOS_LABEL}.plist"


def _xml_escape(text: str) -> str:
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def _macos_set(enabled: bool) -> None:
    f = _macos_file()
    if enabled:
        f.parent.mkdir(parents=True, exist_ok=True)
        # _launch_command() returns a ready-to-run, shell-quoted command line, so
        # run it through `/bin/sh -c` rather than trying to split it into argv.
        cmd = _xml_escape(_launch_command())
        f.write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
            '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            '<plist version="1.0">\n'
            "<dict>\n"
            f"  <key>Label</key><string>{_MACOS_LABEL}</string>\n"
            "  <key>ProgramArguments</key>\n"
            "  <array>\n"
            "    <string>/bin/sh</string>\n"
            "    <string>-c</string>\n"
            f"    <string>{cmd}</string>\n"
            "  </array>\n"
            "  <key>RunAtLoad</key><true/>\n"
            "</dict>\n"
            "</plist>\n",
            encoding="utf-8")
    else:
        try:
            f.unlink()
        except FileNotFoundError:
            pass


def _macos_is() -> bool:
    return _macos_file().exists()


# --- Linux -----------------------------------------------------------------
def _linux_file() -> Path:
    return Path.home() / ".config" / "autostart" / "notes-taker.desktop"


def _linux_set(enabled: bool) -> None:
    f = _linux_file()
    if enabled:
        f.parent.mkdir(parents=True, exist_ok=True)
        icon = paths.asset_path("notes-taker.png")
        f.write_text(
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=NotesTaker\n"
            f"Exec={_launch_command()}\n"
            f"Icon={icon}\n"
            "Terminal=false\n"
            "X-GNOME-Autostart-enabled=true\n"
            "Comment=Local AI meeting note taker\n",
            encoding="utf-8")
    else:
        try:
            f.unlink()
        except FileNotFoundError:
            pass


def _linux_is() -> bool:
    return _linux_file().exists()


# --- public ----------------------------------------------------------------
def set_enabled(enabled: bool) -> None:
    if os.name == "nt":
        _win_set(enabled)
    elif sys.platform == "darwin":
        _macos_set(enabled)
    else:
        _linux_set(enabled)
    log.info("Start-on-login %s", "enabled" if enabled else "disabled")


def is_enabled() -> bool:
    if os.name == "nt":
        return _win_is()
    if sys.platform == "darwin":
        return _macos_is()
    return _linux_is()
