"""Local FastAPI backend for the React UI.

REST endpoints drive actions; a WebSocket at /ws streams live events (recording
state, transcript lines, and download/setup progress for real progress bars).
The built React app (notes_taker/webui/dist) is served as static files, so the
whole thing is one local app with no browser tab required when run via pywebview.
"""
from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import paths, models, deps
from .config import Config, coerce
from .engine import Engine
from .storage import list_sessions, resolve_session, session_duration_seconds
from .util import get_logger

log = get_logger("notes_taker.server")

WEBUI_DIST = Path(__file__).resolve().parent / "webui" / "dist"
REPO_URL = "https://github.com/elevchyt/notes-taker"


# ---------------------------------------------------------------------------
# WebSocket broadcast hub (thread-safe emit from engine/download worker threads)
# ---------------------------------------------------------------------------
class Hub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()
        self.loop: Optional[asyncio.AbstractEventLoop] = None
        self.queue: Optional[asyncio.Queue] = None

    def attach(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop
        self.queue = asyncio.Queue()

    async def run(self) -> None:
        assert self.queue is not None
        while True:
            msg = await self.queue.get()
            for ws in list(self.clients):
                try:
                    await ws.send_json(msg)
                except Exception:
                    self.clients.discard(ws)

    def emit(self, msg: dict) -> None:
        """Safe to call from any thread."""
        if self.loop and self.queue:
            try:
                self.loop.call_soon_threadsafe(self.queue.put_nowait, msg)
            except RuntimeError:
                pass


class AppState:
    def __init__(self) -> None:
        self.config = Config.load()
        self.engine = Engine(self.config)
        self.hub = Hub()
        self.start_epoch: float = 0.0
        self.busy: Optional[str] = None  # label of a running long task, if any

        self.engine.on_transcript = lambda text: self.hub.emit(
            {"type": "transcript", "text": text, "ts": time.strftime("%H:%M:%S")})
        self.engine.on_state = lambda running: self.hub.emit(self.state_event())

    def state_event(self) -> dict:
        running = self.engine.is_running
        sess = self.engine.session
        return {
            "type": "state",
            "running": running,
            "session": sess.dir.name if (running and sess) else None,
            "sources": getattr(self.engine._capture, "active_sources", []) if running else [],
            "elapsed": int(time.time() - self.start_epoch) if (running and self.start_epoch) else 0,
            "busy": self.busy,
        }

    def progress_cb(self, task: str):
        last = {"pct": -1}

        def cb(read: int, total: int):
            pct = int(read * 100 / total) if total else -1
            if pct == last["pct"]:
                return
            last["pct"] = pct
            self.hub.emit({"type": "progress", "task": task, "pct": pct,
                           "read": read, "total": total})
        return cb


state = AppState()


# ---------------------------------------------------------------------------
# Route a copy of notes_taker logs to the UI as toast/log events.
# ---------------------------------------------------------------------------
class _HubLogHandler(logging.Handler):
    def emit(self, record):
        try:
            msg = record.getMessage()
        except Exception:
            return
        state.hub.emit({"type": "log", "level": record.levelname.lower(), "msg": msg})


app = FastAPI(title="NotesTaker")


@app.on_event("startup")
async def _startup():
    loop = asyncio.get_running_loop()
    state.hub.attach(loop)
    loop.create_task(state.hub.run())
    h = _HubLogHandler()
    h.setLevel(logging.INFO)
    logging.getLogger("notes_taker").addHandler(h)
    log.info("Backend ready")


# ---- health & websocket --------------------------------------------------
@app.get("/api/health")
async def health():
    return {"ok": True, "version": _version()}


@app.websocket("/ws")
async def ws(ws: WebSocket):
    await ws.accept()
    state.hub.clients.add(ws)
    await ws.send_json(state.state_event())
    await ws.send_json({"type": "setup", **setup_status()})
    try:
        while True:
            await ws.receive_text()  # we ignore inbound messages (keep-alive)
    except WebSocketDisconnect:
        pass
    finally:
        state.hub.clients.discard(ws)


# ---- recording -----------------------------------------------------------
@app.get("/api/state")
async def get_state():
    return state.state_event()


@app.post("/api/recording/start")
async def start_recording(body: dict | None = None):
    if state.engine.is_running:
        return JSONResponse({"ok": False, "error": "already running"}, status_code=409)
    st = setup_status()
    if not st["ready"]:
        return JSONResponse({"ok": False, "error": "not_set_up"}, status_code=412)
    state.config = Config.load()
    state.engine.config = state.config
    title = (body or {}).get("title")
    # Set the clock BEFORE starting: engine.start() fires the first on_state
    # event synchronously, and state_event() reads start_epoch. If it were still
    # 0 the elapsed time would be computed as (now - 0) = the full Unix epoch.
    state.start_epoch = time.time()
    try:
        await asyncio.to_thread(state.engine.start, title)
    except Exception as exc:
        state.start_epoch = 0.0
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)
    return {"ok": True, "session": state.engine.session.dir.name}


@app.post("/api/recording/stop")
async def stop_recording():
    if not state.engine.is_running:
        return {"ok": True}
    state.busy = "Summarizing"
    state.hub.emit(state.state_event())

    def do_stop():
        return state.engine.stop()

    session = await asyncio.to_thread(do_stop)
    state.start_epoch = 0.0
    state.busy = None
    state.hub.emit(state.state_event())
    state.hub.emit({"type": "sessions_changed"})
    name = session.dir.name if session else None
    if name:
        state.hub.emit({"type": "open_session", "name": name})
    # The engine returns no session when the recording was too short and was
    # discarded as accidental; tell the UI so it can say so instead of summarizing.
    return {"ok": True, "session": name, "discarded": name is None}


# ---- sessions ------------------------------------------------------------
@app.get("/api/sessions")
async def get_sessions(offset: int = 0, limit: int = 0):
    """Paginated session list. ``limit<=0`` returns everything (oldest behavior).
    Reading metadata is deferred to the requested page so paging stays cheap."""
    all_sessions = list_sessions()
    total = len(all_sessions)
    offset = max(0, offset)
    page = all_sessions[offset:offset + limit] if limit and limit > 0 \
        else all_sessions[offset:]
    items = []
    for s in page:
        m = s.read_meta()
        items.append({
            "name": s.dir.name,
            "title": m.get("title", s.dir.name),
            "started_at": m.get("started_at"),
            "duration": session_duration_seconds(m),
            "chunks": m.get("chunks", 0),
            "summarized": bool(m.get("summarized")),
        })
    return {
        "items": items,
        "total": total,
        "offset": offset,
        "limit": limit,
        "has_more": offset + len(items) < total,
    }


@app.get("/api/sessions/{name}")
async def get_session(name: str):
    s = resolve_session(name)
    if not s:
        return JSONResponse({"error": "not found"}, status_code=404)
    return {
        "name": s.dir.name,
        "meta": s.read_meta(),
        "transcript": s.read_transcript(),
        "summary": s.summary_path.read_text(encoding="utf-8") if s.summary_path.exists() else "",
        "has_audio": s.has_audio(),
    }


@app.get("/api/sessions/{name}/audio")
async def get_session_audio(name: str):
    s = resolve_session(name)
    if not s:
        return JSONResponse({"error": "not found"}, status_code=404)
    # Building the combined WAV can touch many files; keep the event loop free.
    path = await asyncio.to_thread(s.build_combined_audio)
    if not path or not path.exists():
        return JSONResponse({"error": "no audio for this session"}, status_code=404)
    media = "audio/ogg" if path.suffix == ".ogg" else "audio/wav"
    # FileResponse honors HTTP Range requests, so the player can seek.
    return FileResponse(str(path), media_type=media,
                        filename=f"{s.dir.name}{path.suffix}")


@app.post("/api/sessions/{name}/share")
async def share_session_ep(name: str):
    s = resolve_session(name)
    if not s:
        return JSONResponse({"error": "not found"}, status_code=404)
    if not s.summary_path.exists():
        return JSONResponse(
            {"ok": False, "error": "No notes to share yet — summarize the session first."},
            status_code=400)
    # Prepend the project link so a shared paste always points back to the app.
    text = f"Generated with NotesTaker — {REPO_URL}\n\n" \
           f"{s.summary_path.read_text(encoding='utf-8')}"
    cfg = Config.load()
    api_key = cfg.get("sharing.pastebin_api_key", "") or ""
    title = s.read_meta().get("title") or s.dir.name

    from .share import ShareError, share_to_pastebin
    try:
        res = await asyncio.to_thread(share_to_pastebin, text, api_key=api_key,
                                      title=title)
        return {"ok": True, **res}
    except ShareError as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
    except Exception as exc:
        log.error("Share to Pastebin failed: %s", exc)
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)


@app.post("/api/sessions/{name}/summarize")
async def summarize_session_ep(name: str, body: dict | None = None):
    s = resolve_session(name)
    if not s:
        return JSONResponse({"error": "not found"}, status_code=404)
    cfg = Config.load()
    backend = (body or {}).get("backend")
    if backend:
        cfg.set("summarizer.backend", backend)
    state.busy = "Summarizing"
    state.hub.emit(state.state_event())
    try:
        from .summarize import summarize_session
        await asyncio.to_thread(summarize_session, s, cfg)
        ok, err = True, None
    except Exception as exc:
        ok, err = False, str(exc)
    state.busy = None
    state.hub.emit(state.state_event())
    state.hub.emit({"type": "sessions_changed"})
    return {"ok": ok, "error": err}


# ---- config --------------------------------------------------------------
@app.get("/api/config")
async def get_config():
    return Config.load().data


@app.patch("/api/config")
async def patch_config(updates: dict):
    cfg = Config.load()
    for k, v in (updates or {}).items():
        cfg.set(k, coerce(v) if isinstance(v, str) else v)
    cfg.save()
    state.config = cfg
    # Apply the OS-level start-on-login hook when that setting changes.
    if updates and "start_on_login" in updates:
        try:
            from . import autostart
            autostart.set_enabled(bool(cfg.get("start_on_login")))
        except Exception as exc:
            log.error("Could not update start-on-login: %s", exc)
    return cfg.data


# ---- models & setup ------------------------------------------------------
def setup_status() -> dict:
    st = models.status()
    cfg = Config.load()
    wkey = cfg.get("whisper_model", models.DEFAULT_WHISPER_MODEL)
    ready = bool(st["whisper_exe"]) and models.have_whisper_model(wkey)
    llm_ready = bool(st["llama_server_exe"]) and models.have_llm_model(
        cfg.get("summarizer.local_model", models.DEFAULT_LLM_MODEL))
    return {**st, "ready": ready, "llm_ready": llm_ready}


@app.get("/api/setup/status")
async def get_setup_status():
    return setup_status()


@app.get("/api/models")
async def get_models():
    whisper = [{"key": k, "size_mb": v["size_mb"], "multilingual": v["multilingual"],
                "downloaded": models.have_whisper_model(k)}
               for k, v in models.WHISPER_MODELS.items()]
    llm = [{"key": k, "size_mb": v["size_mb"], "desc": v["desc"],
            "downloaded": models.have_llm_model(k)}
           for k, v in models.LLM_MODELS.items()]
    return {"whisper": whisper, "llm": llm,
            "default_whisper": models.DEFAULT_WHISPER_MODEL,
            "default_llm": models.DEFAULT_LLM_MODEL}


@app.post("/api/models/download")
async def download_model(body: dict):
    key = body.get("key")
    if not key:
        return JSONResponse({"ok": False, "error": "key required"}, status_code=400)
    cb = state.progress_cb(f"model:{key}")

    def do():
        if key in models.WHISPER_MODELS:
            models.download_whisper_model(key, progress_cb=cb)
        elif key in models.LLM_MODELS:
            models.download_llm_model(key, progress_cb=cb)
        else:
            raise KeyError(f"unknown model {key}")

    return await _run_task(f"model:{key}", do)


@app.post("/api/setup/install")
async def setup_install(body: dict | None = None):
    cfg = Config.load()
    wkey = cfg.get("whisper_model", models.DEFAULT_WHISPER_MODEL)
    lkey = cfg.get("summarizer.local_model", models.DEFAULT_LLM_MODEL)
    skip_llm = bool((body or {}).get("skip_llm", False))
    cb = state.progress_cb("setup")

    def do():
        deps.bootstrap(whisper_model=wkey, llm_model=lkey, skip_llm=skip_llm,
                       progress_cb=cb)

    return await _run_task("setup", do)


async def _run_task(task: str, fn) -> dict:
    state.busy = task
    state.hub.emit(state.state_event())
    state.hub.emit({"type": "progress", "task": task, "pct": 0, "read": 0, "total": 0})
    ok, err = True, None
    try:
        await asyncio.to_thread(fn)
    except Exception as exc:
        ok, err = False, str(exc)
        log.error("%s failed: %s", task, exc)
    state.busy = None
    state.hub.emit({"type": "progress", "task": task, "pct": 100 if ok else -1,
                    "read": 0, "total": 0, "done": True, "error": err})
    state.hub.emit(state.state_event())
    state.hub.emit({"type": "setup", **setup_status()})
    state.hub.emit({"type": "models_changed"})
    return {"ok": ok, "error": err}


# ---- devices & doctor ----------------------------------------------------
@app.get("/api/devices")
async def get_devices():
    try:
        from .audio import list_devices
        return list_devices()
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


@app.post("/api/open-folder")
async def open_folder(body: dict | None = None):
    which = (body or {}).get("which", "sessions")
    target = paths.SESSIONS if which == "sessions" else paths.ROOT
    if which == "session" and (body or {}).get("name"):
        s = resolve_session(body["name"])
        if s:
            target = s.dir
    import os, subprocess, sys
    target.mkdir(parents=True, exist_ok=True)
    try:
        if os.name == "nt":
            os.startfile(str(target))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(target)])
        else:
            subprocess.Popen(["xdg-open", str(target)])
    except Exception as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)
    return {"ok": True}


@app.post("/api/open-external")
async def open_external(body: dict | None = None):
    """Open an http(s) URL in the system's default browser. The UI runs inside a
    Chrome --app window, so links must be handed to the OS opener to land in a
    normal browser tab instead of navigating the app window."""
    url = (body or {}).get("url", "")
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        return JSONResponse({"ok": False, "error": "invalid url"}, status_code=400)
    import os, subprocess, sys
    try:
        if os.name == "nt":
            os.startfile(url)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", url])
        else:
            subprocess.Popen(["xdg-open", url])
    except Exception as exc:
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)
    return {"ok": True}


def _version() -> str:
    from . import __version__
    return __version__


# ---- static frontend (mounted last so /api and /ws win) ------------------
def _mount_static():
    if WEBUI_DIST.exists() and (WEBUI_DIST / "index.html").exists():
        app.mount("/", StaticFiles(directory=str(WEBUI_DIST), html=True), name="webui")
    else:
        @app.get("/", response_class=HTMLResponse)
        async def _placeholder():
            return (
                "<html><body style='font-family:system-ui;background:#0b0b0d;"
                "color:#eee;padding:40px'><h2>NotesTaker</h2><p>The web UI is not "
                "built yet. Run <code>build_frontend.ps1</code> (or "
                "<code>pnpm --dir notes_taker/webui build</code>).</p></body></html>")


_mount_static()
