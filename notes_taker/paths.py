"""Central, install-folder-relative path resolution.

Everything (binaries, models, transcripts, summaries, logs, config) lives under
the install folder so the whole tool is self-contained and portable, exactly as
required: transcripts + summaries are stored in the installation folder.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def install_root() -> Path:
    """The notes-taker install directory (the repo / unzip / exe folder).

    Overridable with NOTES_TAKER_HOME for advanced setups. Resolution order:
      1. NOTES_TAKER_HOME, if set.
      2. When packaged as a single .exe (PyInstaller sets ``sys.frozen``): the
         folder that contains NotesTaker.exe, so data/ + config.json sit next to
         the exe (NOT the temporary extraction dir).
      3. Otherwise: the parent of the ``notes_taker`` package directory.
    """
    env = os.environ.get("NOTES_TAKER_HOME")
    if env:
        return Path(env).expanduser().resolve()
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


ROOT = install_root()
DATA = ROOT / "data"
BIN = DATA / "bin"
MODELS = DATA / "models"
SESSIONS = DATA / "sessions"
LOG_DIR = DATA / "logs"

WHISPER_BIN_DIR = BIN / "whisper"
LLAMA_BIN_DIR = BIN / "llama"
WHISPER_MODELS_DIR = MODELS / "whisper"
LLM_MODELS_DIR = MODELS / "llm"

CONFIG_PATH = ROOT / "config.json"
CONFIG_EXAMPLE_PATH = ROOT / "config.example.json"
VENV_DIR = ROOT / ".venv"

# Runtime control files (simple file-based IPC for `notes-taker stop`)
RUN_DIR = DATA / "run"
PID_FILE = RUN_DIR / "engine.pid"
STOP_FLAG = RUN_DIR / "stop.flag"
STATUS_FILE = RUN_DIR / "status.json"


def resource_dir() -> Path:
    """Directory holding bundled, read-only resources (e.g. assets/).

    In a PyInstaller onefile build these are extracted to ``sys._MEIPASS``; from
    source they live next to the package's parent (the repo root)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return ROOT


def asset_path(name: str) -> Path:
    return resource_dir() / "assets" / name


def ensure_dirs() -> None:
    for d in (DATA, BIN, MODELS, SESSIONS, LOG_DIR, WHISPER_BIN_DIR, LLAMA_BIN_DIR,
              WHISPER_MODELS_DIR, LLM_MODELS_DIR, RUN_DIR):
        d.mkdir(parents=True, exist_ok=True)


def _exe(name: str) -> str:
    return name + (".exe" if os.name == "nt" else "")


def whisper_exe() -> Path | None:
    """Locate the whisper.cpp CLI (newer ``whisper-cli`` or legacy ``main``)."""
    for name in ("whisper-cli", "main", "whisper"):
        for p in WHISPER_BIN_DIR.rglob(_exe(name)):
            if p.is_file():
                return p
    return None


def llama_server_exe() -> Path | None:
    for p in LLAMA_BIN_DIR.rglob(_exe("llama-server")):
        if p.is_file():
            return p
    return None


def llama_cli_exe() -> Path | None:
    for name in ("llama-cli", "main"):
        for p in LLAMA_BIN_DIR.rglob(_exe(name)):
            if p.is_file():
                return p
    return None


def venv_python() -> Path:
    if os.name == "nt":
        return VENV_DIR / "Scripts" / "python.exe"
    return VENV_DIR / "bin" / "python"
