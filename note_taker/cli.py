"""Command-line interface.

  note-taker                 # launch the desktop app (React UI in a native window)
  note-taker desktop         # same as above
  note-taker serve [--browser] [--port N]   # run the backend, optionally open a browser
  note-taker gui             # legacy Tkinter UI (fallback)
  note-taker tray            # minimal system-tray controller (alternative)
  note-taker start [--title] # headless recording until `stop`/Ctrl+C
  note-taker stop            # stop a running headless recording
  note-taker status          # show whether a recording is active
  note-taker install [...]   # download/install binaries + models
  note-taker doctor          # environment & dependency check
  note-taker models ...      # list/download models, pick the whisper model
  note-taker config ...      # show/get/set configuration
  note-taker sessions        # list recorded sessions
  note-taker summarize <ref> # (re)summarize a stored session ("latest" allowed)
  note-taker transcribe <wav># one-off transcription of a wav file
  note-taker list-devices    # list audio input devices
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__, paths, models
from .config import Config, coerce
from .util import get_logger

log = get_logger("note_taker.cli")


def _cmd_desktop(args) -> int:
    from .desktop import run_desktop
    run_desktop()
    return 0


def _cmd_serve(args) -> int:
    from .desktop import serve
    serve(port=args.port, open_browser=args.browser)
    return 0


def _cmd_gui(args) -> int:
    from .gui import main as gui_main
    gui_main(Config.load())
    return 0


def _cmd_tray(args) -> int:
    from .tray import main as tray_main
    tray_main(Config.load())
    return 0


def _cmd_start(args) -> int:
    from .engine import Engine, read_status
    status = read_status()
    if status and status.get("running"):
        print(f"A recording already appears to be running (pid {status.get('pid')}).",
              file=sys.stderr)
        return 1
    cfg = Config.load()
    engine = Engine(cfg)
    session = engine.start(title=args.title)
    print(f"Recording -> {session.dir}")
    print("Sources:", ", ".join(getattr(engine._capture, "active_sources", [])) or "none")
    print("Press Ctrl+C (or run `note-taker stop` elsewhere) to finish.")
    engine.wait_until_stopped()
    engine.stop(summarize=not args.no_summary)
    print(f"Done. Transcript: {session.transcript_path}")
    if not args.no_summary and session.summary_path.exists():
        print(f"Summary:    {session.summary_path}")
    return 0


def _cmd_stop(args) -> int:
    from .engine import request_stop
    found = request_stop()
    if found:
        print("Stop signal sent to the running recording.")
        return 0
    print("No running recording found (stop flag written anyway).", file=sys.stderr)
    return 1


def _cmd_status(args) -> int:
    from .engine import read_status
    status = read_status()
    if not status or not status.get("running"):
        print("Idle — no active recording.")
        return 0
    print(f"Recording (pid {status.get('pid')})")
    print(f"  session : {status.get('session')}")
    print(f"  sources : {', '.join(status.get('sources') or [])}")
    if status.get("last_text"):
        print(f"  latest  : {status['last_text'][-160:]}")
    return 0


def _cmd_install(args) -> int:
    from . import deps
    deps.bootstrap(
        whisper_model=args.whisper_model,
        llm_model=args.llm_model,
        skip_binaries=args.skip_binaries,
        skip_llm=args.skip_llm,
        binaries_only=args.binaries_only,
        force=args.force,
    )
    return 0


def _cmd_doctor(args) -> int:
    cfg = Config.load()
    st = models.status()
    print(f"Note Taker {__version__}")
    print(f"Python      : {sys.version.split()[0]} ({sys.executable})")
    print(f"Install dir : {paths.ROOT}")
    print(f"Config      : {paths.CONFIG_PATH} ({'present' if paths.CONFIG_PATH.exists() else 'missing'})")
    print("Binaries:")
    print(f"  whisper.cpp  : {st['whisper_exe'] or 'NOT INSTALLED'}")
    print(f"  llama-server : {st['llama_server_exe'] or 'NOT INSTALLED'}")
    print(f"  llama-cli    : {st['llama_cli_exe'] or 'NOT INSTALLED'}")
    print(f"Whisper models : {', '.join(st['whisper_models']) or 'none'}")
    print(f"LLM models     : {', '.join(st['llm_models']) or 'none'}")
    print("Config summary:")
    print(f"  language        : {cfg.get('language')}")
    print(f"  whisper_model   : {cfg.get('whisper_model')}")
    print(f"  summarizer      : {cfg.get('summarizer.backend')} "
          f"(local model: {cfg.get('summarizer.local_model')})")
    print(f"  capture mic/sys : {cfg.get('audio.capture_mic')}/{cfg.get('audio.capture_system')}")
    # Audio probe (optional, may fail if deps not installed)
    try:
        from .audio import list_devices
        dev = list_devices()
        print(f"Audio: default mic='{dev['default_microphone']}', "
              f"default speaker='{dev['default_speaker']}', "
              f"loopback inputs={len(dev['loopback_inputs'])}")
    except Exception as exc:
        print(f"Audio: probe unavailable ({exc})")
    return 0


def _cmd_models(args) -> int:
    if args.models_cmd == "list":
        print("Whisper models (* = downloaded):")
        for key, spec in models.WHISPER_MODELS.items():
            mark = "*" if models.have_whisper_model(key) else " "
            ml = "multilingual" if spec["multilingual"] else "english-only "
            print(f"  [{mark}] {key:18} {ml}  ~{spec['size_mb']} MB")
        print("\nLLM models for local summarization (* = downloaded):")
        for key, spec in models.LLM_MODELS.items():
            mark = "*" if models.have_llm_model(key) else " "
            print(f"  [{mark}] {key:24} ~{spec['size_mb']} MB  {spec['desc']}")
        return 0
    if args.models_cmd == "download":
        key = args.key
        if key in models.WHISPER_MODELS:
            models.download_whisper_model(key, force=args.force)
        elif key in models.LLM_MODELS:
            models.download_llm_model(key, force=args.force)
        else:
            print(f"Unknown model key '{key}'. See `note-taker models list`.",
                  file=sys.stderr)
            return 1
        return 0
    if args.models_cmd == "set-whisper":
        if args.key not in models.WHISPER_MODELS:
            print(f"Unknown whisper model '{args.key}'.", file=sys.stderr)
            return 1
        cfg = Config.load()
        cfg.set("whisper_model", args.key)
        cfg.save()
        print(f"whisper_model = {args.key}")
        if not models.have_whisper_model(args.key):
            print(f"(not downloaded yet — run `note-taker models download {args.key}`)")
        return 0
    return 1


def _cmd_config(args) -> int:
    cfg = Config.load()
    if args.config_cmd == "show":
        print(cfg.to_json())
        return 0
    if args.config_cmd == "get":
        print(cfg.get(args.key))
        return 0
    if args.config_cmd == "set":
        cfg.set(args.key, coerce(args.value))
        cfg.save()
        print(f"{args.key} = {cfg.get(args.key)}")
        return 0
    if args.config_cmd == "path":
        print(paths.CONFIG_PATH)
        return 0
    return 1


def _cmd_sessions(args) -> int:
    from .storage import list_sessions
    sessions = list_sessions()
    if not sessions:
        print("No sessions yet.")
        return 0
    for s in sessions:
        meta = s.read_meta()
        flag = "summarized" if meta.get("summarized") else "transcript-only"
        print(f"  {s.dir.name:24} chunks={meta.get('chunks', 0):<4} {flag}")
    print(f"\nStored under: {paths.SESSIONS}")
    return 0


def _cmd_summarize(args) -> int:
    from .storage import resolve_session
    from .summarize import summarize_session, SummarizationError
    session = resolve_session(args.session)
    if not session:
        print(f"Session not found: {args.session}", file=sys.stderr)
        return 1
    cfg = Config.load()
    if args.backend:
        cfg.set("summarizer.backend", args.backend)
    try:
        path = summarize_session(session, cfg)
    except SummarizationError as exc:
        print(f"Summarization failed: {exc}", file=sys.stderr)
        return 1
    print(f"Summary written: {path}")
    return 0


def _cmd_transcribe(args) -> int:
    from .transcribe import WhisperTranscriber, TranscriptionError
    cfg = Config.load()
    try:
        tr = WhisperTranscriber(cfg.get("whisper_model", "small.en"),
                                language=cfg.get("language", "en"),
                                threads=int(cfg.get("transcription.threads", 0) or 0))
        text = tr.transcribe_file(Path(args.wav))
    except TranscriptionError as exc:
        print(f"Transcription failed: {exc}", file=sys.stderr)
        return 1
    print(text)
    return 0


def _cmd_list_devices(args) -> int:
    try:
        from .audio import list_devices
        dev = list_devices()
    except Exception as exc:
        print(f"Could not enumerate audio devices: {exc}", file=sys.stderr)
        return 1
    print(f"Default microphone : {dev['default_microphone']}")
    print(f"Default speaker    : {dev['default_speaker']}")
    print("\nMicrophones:")
    for m in dev["microphones"]:
        print(f"  - {m['name']}  ({m['channels']} ch)")
    print("\nLoopback inputs (system audio):")
    for m in dev["loopback_inputs"]:
        print(f"  - {m['name']}  ({m['channels']} ch)")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="note-taker", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=f"note-taker {__version__}")
    sub = p.add_subparsers(dest="command")

    sub.add_parser("desktop", help="Launch the desktop app (React UI, native window). Default.")
    sv = sub.add_parser("serve", help="Run the backend server (optionally open a browser).")
    sv.add_argument("--browser", action="store_true", help="Open the UI in your browser.")
    sv.add_argument("--port", type=int, default=None, help="Port (default: auto).")
    sub.add_parser("gui", help="Legacy Tkinter UI (fallback).")
    sub.add_parser("tray", help="Launch the minimal system-tray controller.")

    sp = sub.add_parser("start", help="Start a headless recording.")
    sp.add_argument("--title", help="Optional session title.")
    sp.add_argument("--no-summary", action="store_true",
                    help="Do not summarize automatically when stopping.")

    sub.add_parser("stop", help="Stop a running headless recording.")
    sub.add_parser("status", help="Show recording status.")

    ip = sub.add_parser("install", help="Download/install binaries and models.")
    ip.add_argument("--whisper-model", default=models.DEFAULT_WHISPER_MODEL)
    ip.add_argument("--llm-model", default=models.DEFAULT_LLM_MODEL)
    ip.add_argument("--skip-binaries", action="store_true")
    ip.add_argument("--skip-llm", action="store_true",
                    help="Skip the local LLM binary + model (use claude/opencode instead).")
    ip.add_argument("--binaries-only", action="store_true")
    ip.add_argument("--force", action="store_true", help="Re-download even if present.")

    sub.add_parser("doctor", help="Print environment & dependency status.")

    mp = sub.add_parser("models", help="Manage models.")
    msub = mp.add_subparsers(dest="models_cmd", required=True)
    msub.add_parser("list", help="List whisper + LLM models.")
    md = msub.add_parser("download", help="Download a model by key.")
    md.add_argument("key")
    md.add_argument("--force", action="store_true")
    ms = msub.add_parser("set-whisper", help="Set the active whisper model.")
    ms.add_argument("key")

    cp = sub.add_parser("config", help="Show/get/set configuration.")
    csub = cp.add_subparsers(dest="config_cmd", required=True)
    csub.add_parser("show")
    csub.add_parser("path")
    cg = csub.add_parser("get")
    cg.add_argument("key")
    cs = csub.add_parser("set")
    cs.add_argument("key")
    cs.add_argument("value")

    sub.add_parser("sessions", help="List recorded sessions.")

    smp = sub.add_parser("summarize", help="(Re)summarize a stored session.")
    smp.add_argument("session", nargs="?", default="latest",
                     help="Session name, path, or 'latest' (default).")
    smp.add_argument("--backend", choices=["local", "claude", "opencode", "ollama"],
                     help="Override the summarizer backend for this run.")

    tp = sub.add_parser("transcribe", help="Transcribe a single wav file.")
    tp.add_argument("wav")

    sub.add_parser("list-devices", help="List audio input devices.")
    return p


_DISPATCH = {
    "desktop": _cmd_desktop,
    "serve": _cmd_serve,
    "gui": _cmd_gui,
    "tray": _cmd_tray,
    "start": _cmd_start,
    "stop": _cmd_stop,
    "status": _cmd_status,
    "install": _cmd_install,
    "doctor": _cmd_doctor,
    "models": _cmd_models,
    "config": _cmd_config,
    "sessions": _cmd_sessions,
    "summarize": _cmd_summarize,
    "transcribe": _cmd_transcribe,
    "list-devices": _cmd_list_devices,
}


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    command = args.command or "desktop"
    handler = _DISPATCH.get(command)
    if not handler:
        parser.print_help()
        return 1
    try:
        return handler(args)
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
