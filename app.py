#!/usr/bin/env python3
"""Entry point for the single-file ``NotesTaker.exe`` (PyInstaller target).

Double-clicking the exe launches with no arguments, which opens the desktop app.
The exe also accepts the normal CLI subcommands if run from a terminal, e.g.
``NotesTaker.exe doctor`` or ``NotesTaker.exe install``.
"""
import multiprocessing

from notes_taker.cli import main

if __name__ == "__main__":
    multiprocessing.freeze_support()  # harmless guard for frozen child processes
    raise SystemExit(main())
