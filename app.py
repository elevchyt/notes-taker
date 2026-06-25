#!/usr/bin/env python3
"""Entry point for the single-file ``NoteTaker.exe`` (PyInstaller target).

Double-clicking the exe launches with no arguments, which opens the desktop app.
The exe also accepts the normal CLI subcommands if run from a terminal, e.g.
``NoteTaker.exe doctor`` or ``NoteTaker.exe install``.
"""
import multiprocessing

from note_taker.cli import main

if __name__ == "__main__":
    multiprocessing.freeze_support()  # harmless guard for frozen child processes
    raise SystemExit(main())
