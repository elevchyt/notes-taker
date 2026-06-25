#!/usr/bin/env python3
"""One-shot installer for Note Taker.

Run with any Python 3.9+:

    python install.py                 # full install (binaries + models + venv)
    python install.py --skip-llm      # skip the local LLM (use claude/opencode)
    python install.py --whisper-model small --llm-model qwen2.5-1.5b-instruct

Steps:
  1. Create a local virtual environment in .venv/
  2. Install the Python dependencies (requirements.txt) into it
  3. Download whisper.cpp + llama.cpp prebuilt binaries into data/bin/
  4. Download the selected whisper + LLM model files into data/models/
  5. Write a default config.json

Only the Python standard library is used here, so this runs before any
dependency is installed. Everything lands inside this folder.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))  # make the note_taker package importable


def _venv_python(venv_dir: Path) -> Path:
    if os.name == "nt":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


def create_venv(venv_dir: Path) -> Path:
    py = _venv_python(venv_dir)
    if py.exists():
        print(f"[1/5] venv already exists: {venv_dir}")
        return py
    print(f"[1/5] Creating virtual environment: {venv_dir}")
    if sys.version_info < (3, 9):
        print("  WARNING: Python 3.9+ is recommended. Detected "
              f"{sys.version.split()[0]}.")
    builder = venv.EnvBuilder(with_pip=True, upgrade_deps=False)
    builder.create(str(venv_dir))
    return py


def pip_install(py: Path, req: Path) -> None:
    print("[2/5] Installing Python dependencies into the venv...")
    subprocess.check_call([str(py), "-m", "pip", "install", "--upgrade", "pip"])
    subprocess.check_call([str(py), "-m", "pip", "install", "-r", str(req)])


def create_shortcuts(venv_dir: Path) -> None:
    """Create Desktop + Start Menu shortcuts that launch the app (Windows only)."""
    if os.name != "nt":
        return
    pythonw = venv_dir / "Scripts" / "pythonw.exe"
    target = pythonw if pythonw.exists() else _venv_python(venv_dir)
    ps = (
        "$ErrorActionPreference='Stop';"
        "$w = New-Object -ComObject WScript.Shell;"
        "$targets = @([Environment]::GetFolderPath('Desktop'),"
        " (Join-Path ([Environment]::GetFolderPath('StartMenu')) 'Programs'));"
        "foreach ($d in $targets) {"
        "  if (-not (Test-Path $d)) { continue }"
        "  $lnk = $w.CreateShortcut((Join-Path $d 'Note Taker.lnk'));"
        f"  $lnk.TargetPath = '{target}';"
        "  $lnk.Arguments = '-m note_taker desktop';"
        f"  $lnk.WorkingDirectory = '{ROOT}';"
        f"  $ico = '{ROOT / 'assets' / 'note-taker.ico'}';"
        "  if (Test-Path $ico) { $lnk.IconLocation = $ico };"
        "  $lnk.Description = 'Local AI meeting note taker';"
        "  $lnk.Save();"
        "}"
    )
    try:
        subprocess.check_call(["powershell", "-NoProfile", "-NonInteractive",
                               "-Command", ps])
        print("[+] Created Desktop and Start Menu shortcuts: 'Note Taker'.")
    except Exception as exc:
        print(f"[!] Could not create shortcuts ({exc}). You can still launch via "
              "'Note Taker.vbs' in this folder.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Install Note Taker and its dependencies.")
    parser.add_argument("--whisper-model", default="base.en",
                        help="Whisper model to download (default: base.en, ~142 MB). "
                             "Use 'small'/'medium' for higher accuracy, 'tiny.en' for speed.")
    parser.add_argument("--llm-model", default="qwen2.5-3b-instruct",
                        help="Local summarization LLM (default: qwen2.5-3b-instruct).")
    parser.add_argument("--skip-venv", action="store_true",
                        help="Do not create the venv / install pip deps.")
    parser.add_argument("--no-shortcut", action="store_true",
                        help="Do not create Desktop / Start Menu shortcuts.")
    parser.add_argument("--download-models", action="store_true",
                        help="Also download the engine binaries + models now "
                             "(optional). By default these are downloaded from "
                             "inside the app's Setup tab on first run.")
    parser.add_argument("--skip-llm", action="store_true",
                        help="With --download-models: skip the local LLM binary + model.")
    parser.add_argument("--force", action="store_true",
                        help="With --download-models: re-download even if present.")
    args = parser.parse_args()

    venv_dir = ROOT / ".venv"
    if not args.skip_venv:
        py = create_venv(venv_dir)
        pip_install(py, ROOT / "requirements.txt")
    else:
        print("[1-2/4] Skipping venv + pip install.")

    if not args.no_shortcut:
        create_shortcuts(venv_dir)

    # Prepare folders + default config only. The engine binaries and model files
    # are downloaded from *inside the app* (Setup tab) after installation, so the
    # install step stays small and fast.
    from note_taker import deps  # noqa: E402
    print("[3/4] Preparing data folders and default config...")
    deps.prepare(whisper_model=args.whisper_model, llm_model=args.llm_model)

    if args.download_models:
        print("[4/4] Pre-downloading engine binaries + models (--download-models)...")
        deps.bootstrap(whisper_model=args.whisper_model, llm_model=args.llm_model,
                       skip_llm=args.skip_llm, force=args.force, write_config=False)
    else:
        print("[4/4] Skipping downloads - you'll grab them inside the app.")

    print("\n" + "=" * 64)
    print("Note Taker is installed.")
    print("=" * 64)
    if not args.download_models:
        print("On first launch, open the SETUP tab and click")
        print('  "Download everything"  to fetch the engine + models.')
        print("-" * 64)
    if os.name == "nt":
        print("Launch the app:")
        print("    - Double-click the 'Note Taker' Desktop shortcut, or")
        print("    - Double-click 'Note Taker.vbs' in this folder.")
        print("Or from a terminal:")
        print("    note-taker.cmd            (desktop app)")
        print("    note-taker.cmd doctor     (status check)")
    else:
        print("Launch the app:")
        print(f"    {_venv_python(venv_dir)} -m note_taker")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
