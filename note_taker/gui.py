"""Desktop GUI for Note Taker (Tkinter, stdlib-only).

This is the primary interface: a real application window you launch and click.
A big Start/Stop button toggles recording, the live transcript streams in as it
is recognized, past sessions are browsable, and models/settings are managed in
the app (no command line needed).

Threading model: Tk runs on the main thread. Engine callbacks and background
worker results are marshaled back onto the Tk thread through ``ui_queue``, which
is drained by a periodic ``after`` poll.
"""
from __future__ import annotations

import logging
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext

from . import paths, models
from .config import Config
from .engine import Engine
from .storage import list_sessions, Session
from .util import get_logger, human_size

log = get_logger("note_taker.gui")

LANGUAGES = [("English", "en"), ("Greek", "el"), ("Auto-detect", "auto"),
             ("Spanish", "es"), ("French", "fr"), ("German", "de"),
             ("Italian", "it"), ("Portuguese", "pt")]
BACKENDS = ["local", "claude", "opencode", "ollama"]

ACCENT = "#2e7d32"     # green (recording)
IDLE = "#b23b3b"       # red (idle)
BG = "#1e1f22"
PANEL = "#26282d"
FG = "#e6e6e6"
MUTED = "#9aa0a6"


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
        log.error("Could not open %s: %s", path, exc)


class _QueueLogHandler(logging.Handler):
    """Routes note_taker log records into the GUI's status/log pane."""

    def __init__(self, ui_queue: "queue.Queue", sink):
        super().__init__()
        self.ui_queue = ui_queue
        self.sink = sink

    def emit(self, record):
        try:
            msg = self.format(record)
        except Exception:
            return
        self.ui_queue.put(lambda: self.sink(msg))


class NoteTakerGUI:
    def __init__(self, config: Config | None = None):
        self.config = config or Config.load()
        self.engine = Engine(self.config)
        self.engine.on_transcript = lambda text: self.ui_queue.put(
            lambda: self._append_transcript(text))
        self.engine.on_state = lambda running: self.ui_queue.put(
            lambda: self._update_state(running))

        self.ui_queue: "queue.Queue" = queue.Queue()
        self._busy = False
        self._start_time = 0.0
        self._closing = False

        self.root = tk.Tk()
        self.root.title("Note Taker")
        self.root.geometry("980x700")
        self.root.minsize(840, 580)
        self.root.configure(bg=BG)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._set_window_icon()

        self._init_style()
        self._build_header()
        self._build_tabs()
        self._build_statusbar()

        self._attach_log()
        self._refresh_sessions()
        self._load_settings_into_widgets()
        self._refresh_setup_status()
        self._update_state(False)
        self._maybe_prompt_setup()

        self.root.after(100, self._pump)
        self.root.after(1000, self._tick)

    def _set_window_icon(self):
        try:
            ico = paths.asset_path("note-taker.ico")
            if ico.exists():
                self.root.iconbitmap(default=str(ico))
        except Exception as exc:  # non-fatal cosmetic
            log.debug("could not set window icon: %s", exc)

    # ------------------------------------------------------------------ style
    def _init_style(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", background=BG, foreground=FG, fieldbackground=PANEL)
        style.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(6, 6, 6, 0))
        # Tabs grow and brighten when focused/selected.
        style.configure("TNotebook.Tab", background=PANEL, foreground=MUTED,
                        padding=(16, 7), font=("Segoe UI", 10), borderwidth=0)
        style.map(
            "TNotebook.Tab",
            background=[("selected", ACCENT), ("active", "#32343a")],
            foreground=[("selected", "#ffffff"), ("active", FG)],
            padding=[("selected", (24, 12))],
            font=[("selected", ("Segoe UI Semibold", 12))],
            expand=[("selected", (1, 1, 1, 0))],
        )
        style.configure("TFrame", background=BG)
        style.configure("Panel.TFrame", background=PANEL)
        style.configure("TLabel", background=BG, foreground=FG)
        style.configure("Muted.TLabel", background=BG, foreground=MUTED)
        style.configure("Panel.TLabel", background=PANEL, foreground=FG)
        style.configure("Title.TLabel", background=BG, foreground=FG,
                        font=("Segoe UI Semibold", 13))
        style.configure("TButton", padding=6)
        style.configure("TCheckbutton", background=BG, foreground=FG)
        style.configure("Panel.TCheckbutton", background=PANEL, foreground=FG)

    # ----------------------------------------------------------------- header
    def _build_header(self):
        header = ttk.Frame(self.root, padding=(16, 14))
        header.pack(side=tk.TOP, fill=tk.X)

        self.record_btn = tk.Button(
            header, text="●  Start recording", command=self._toggle,
            font=("Segoe UI Semibold", 13), bg=ACCENT, fg="white",
            activebackground=ACCENT, activeforeground="white", relief=tk.FLAT,
            padx=20, pady=12, cursor="hand2", bd=0)
        self.record_btn.pack(side=tk.LEFT)

        info = ttk.Frame(header)
        info.pack(side=tk.LEFT, padx=18)
        self.status_lbl = ttk.Label(info, text="○ Idle", style="Title.TLabel")
        self.status_lbl.pack(anchor="w")
        self.sources_lbl = ttk.Label(info, text="", style="Muted.TLabel")
        self.sources_lbl.pack(anchor="w")

        self.timer_lbl = ttk.Label(header, text="00:00:00", style="Title.TLabel")
        self.timer_lbl.pack(side=tk.RIGHT)

    # ------------------------------------------------------------------- tabs
    def _build_tabs(self):
        self.nb = ttk.Notebook(self.root)
        self.nb.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=12, pady=(0, 8))
        self._build_record_tab()
        self._build_sessions_tab()
        self._build_settings_tab()
        self._build_setup_tab()

    def _build_record_tab(self):
        tab = ttk.Frame(self.nb, padding=8)
        self.nb.add(tab, text="Record")
        ttk.Label(tab, text="Live transcript", style="Muted.TLabel").pack(anchor="w")
        self.transcript = scrolledtext.ScrolledText(
            tab, wrap=tk.WORD, bg=PANEL, fg=FG, insertbackground=FG,
            relief=tk.FLAT, font=("Consolas", 11), padx=10, pady=10)
        self.transcript.pack(fill=tk.BOTH, expand=True, pady=(4, 0))
        self.transcript.configure(state=tk.DISABLED)
        hint = ttk.Label(
            tab, style="Muted.TLabel",
            text="Press Start to record your mic + system audio. Lines appear as "
                 "each chunk is transcribed. The summary is generated when you stop.")
        hint.pack(anchor="w", pady=(6, 0))

    def _build_sessions_tab(self):
        tab = ttk.Frame(self.nb, padding=8)
        self.nb.add(tab, text="Sessions")

        left = ttk.Frame(tab)
        left.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 8))
        ttk.Label(left, text="Recorded sessions", style="Muted.TLabel").pack(anchor="w")
        self.sessions_list = tk.Listbox(
            left, width=30, bg=PANEL, fg=FG, relief=tk.FLAT, highlightthickness=0,
            selectbackground=ACCENT, activestyle="none", font=("Segoe UI", 10))
        self.sessions_list.pack(fill=tk.Y, expand=True, pady=4)
        self.sessions_list.bind("<<ListboxSelect>>", lambda e: self._on_session_select())
        btns = ttk.Frame(left)
        btns.pack(fill=tk.X)
        ttk.Button(btns, text="Refresh", command=self._refresh_sessions).pack(
            side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(btns, text="Open folder",
                   command=lambda: _open_folder(paths.SESSIONS)).pack(
            side=tk.LEFT, fill=tk.X, expand=True)

        right = ttk.Frame(tab)
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sub = ttk.Notebook(right)
        sub.pack(fill=tk.BOTH, expand=True)
        tframe = ttk.Frame(sub, padding=2)
        sframe = ttk.Frame(sub, padding=2)
        sub.add(tframe, text="  Transcript  ")
        sub.add(sframe, text="  Notes (summary)  ")
        self.sess_transcript = scrolledtext.ScrolledText(
            tframe, wrap=tk.WORD, bg=PANEL, fg=FG, relief=tk.FLAT,
            font=("Consolas", 10), padx=8, pady=8)
        self.sess_transcript.pack(fill=tk.BOTH, expand=True)
        self.sess_summary = scrolledtext.ScrolledText(
            sframe, wrap=tk.WORD, bg=PANEL, fg=FG, relief=tk.FLAT,
            font=("Segoe UI", 11), padx=8, pady=8)
        self.sess_summary.pack(fill=tk.BOTH, expand=True)

        actions = ttk.Frame(right, padding=(0, 6))
        actions.pack(fill=tk.X)
        ttk.Label(actions, text="Summarizer:", style="Muted.TLabel").pack(side=tk.LEFT)
        self.sess_backend = ttk.Combobox(actions, values=BACKENDS, width=10,
                                         state="readonly")
        self.sess_backend.set(self.config.get("summarizer.backend", "local"))
        self.sess_backend.pack(side=tk.LEFT, padx=6)
        ttk.Button(actions, text="(Re)summarize selected",
                   command=self._summarize_selected).pack(side=tk.LEFT, padx=6)
        ttk.Button(actions, text="Open session folder",
                   command=self._open_selected_session).pack(side=tk.LEFT)

    def _build_settings_tab(self):
        tab = ttk.Frame(self.nb, padding=16)
        self.nb.add(tab, text="Settings")

        row = 0
        def add_row(label):
            nonlocal row
            ttk.Label(tab, text=label).grid(row=row, column=0, sticky="w", pady=6, padx=(0, 12))
            r = row
            row += 1
            return r

        r = add_row("Language")
        self.var_language = tk.StringVar()
        self.cmb_language = ttk.Combobox(tab, state="readonly", width=24,
                                         values=[f"{n} ({c})" for n, c in LANGUAGES])
        self.cmb_language.grid(row=r, column=1, sticky="w")

        r = add_row("Whisper model")
        self.var_whisper = tk.StringVar()
        self.cmb_whisper = ttk.Combobox(tab, state="readonly", width=24,
                                        values=list(models.WHISPER_MODELS.keys()))
        self.cmb_whisper.grid(row=r, column=1, sticky="w")
        self.lbl_whisper_state = ttk.Label(tab, text="", style="Muted.TLabel")
        self.lbl_whisper_state.grid(row=r, column=2, sticky="w", padx=8)
        self.cmb_whisper.bind("<<ComboboxSelected>>", lambda e: self._refresh_model_states())
        ttk.Button(tab, text="Download model",
                   command=self._download_selected_whisper).grid(row=r, column=3, padx=6)

        r = add_row("Summarizer backend")
        self.cmb_backend = ttk.Combobox(tab, state="readonly", width=24, values=BACKENDS)
        self.cmb_backend.grid(row=r, column=1, sticky="w")

        r = add_row("Local LLM model")
        self.cmb_llm = ttk.Combobox(tab, state="readonly", width=24,
                                    values=list(models.LLM_MODELS.keys()))
        self.cmb_llm.grid(row=r, column=1, sticky="w")
        self.lbl_llm_state = ttk.Label(tab, text="", style="Muted.TLabel")
        self.lbl_llm_state.grid(row=r, column=2, sticky="w", padx=8)
        self.cmb_llm.bind("<<ComboboxSelected>>", lambda e: self._refresh_model_states())
        ttk.Button(tab, text="Download model",
                   command=self._download_selected_llm).grid(row=r, column=3, padx=6)

        r = add_row("Audio sources")
        self.var_mic = tk.BooleanVar()
        self.var_sys = tk.BooleanVar()
        af = ttk.Frame(tab)
        af.grid(row=r, column=1, columnspan=3, sticky="w")
        ttk.Checkbutton(af, text="Microphone", variable=self.var_mic).pack(side=tk.LEFT)
        ttk.Checkbutton(af, text="System audio (loopback)",
                        variable=self.var_sys).pack(side=tk.LEFT, padx=12)

        r = add_row("Chunk seconds")
        self.var_chunk = tk.IntVar()
        ttk.Spinbox(tab, from_=5, to=120, increment=5, width=8,
                    textvariable=self.var_chunk).grid(row=r, column=1, sticky="w")

        r = add_row("Options")
        self.var_keep_audio = tk.BooleanVar()
        self.var_autosum = tk.BooleanVar()
        of = ttk.Frame(tab)
        of.grid(row=r, column=1, columnspan=3, sticky="w")
        ttk.Checkbutton(of, text="Keep raw audio chunks",
                        variable=self.var_keep_audio).pack(side=tk.LEFT)
        ttk.Checkbutton(of, text="Summarize automatically on stop",
                        variable=self.var_autosum).pack(side=tk.LEFT, padx=12)

        save = ttk.Frame(tab)
        save.grid(row=row, column=0, columnspan=4, sticky="w", pady=(18, 0))
        ttk.Button(save, text="Save settings", command=self._save_settings).pack(side=tk.LEFT)
        ttk.Label(save, text="(applies to the next recording)",
                  style="Muted.TLabel").pack(side=tk.LEFT, padx=10)

    def _build_setup_tab(self):
        tab = ttk.Frame(self.nb, padding=12)
        self.nb.add(tab, text="Setup")
        ttk.Label(tab, text="Dependency status", style="Title.TLabel").pack(anchor="w")
        self.setup_status = ttk.Label(tab, text="", style="Muted.TLabel", justify="left")
        self.setup_status.pack(anchor="w", pady=(4, 8))

        bar = ttk.Frame(tab)
        bar.pack(fill=tk.X)
        tk.Button(bar, text="⬇  Download everything", command=self._install_everything,
                  bg=ACCENT, fg="white", relief=tk.FLAT, padx=12, pady=4,
                  activebackground=ACCENT, activeforeground="white",
                  cursor="hand2", bd=0).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(bar, text="Binaries only",
                   command=self._install_binaries).pack(side=tk.LEFT)
        ttk.Button(bar, text="Refresh status",
                   command=self._refresh_setup_status).pack(side=tk.LEFT, padx=6)
        ttk.Button(bar, text="Open install folder",
                   command=lambda: _open_folder(paths.ROOT)).pack(side=tk.LEFT)

        ttk.Label(tab, text="Log", style="Muted.TLabel").pack(anchor="w", pady=(10, 0))
        self.logbox = scrolledtext.ScrolledText(
            tab, wrap=tk.WORD, height=12, bg="#15161a", fg="#cdd0d4",
            relief=tk.FLAT, font=("Consolas", 9), padx=8, pady=8)
        self.logbox.pack(fill=tk.BOTH, expand=True, pady=4)
        self.logbox.configure(state=tk.DISABLED)

    def _build_statusbar(self):
        bar = ttk.Frame(self.root, style="Panel.TFrame", padding=(12, 6))
        bar.pack(side=tk.BOTTOM, fill=tk.X)
        self.status_text = ttk.Label(bar, text="Ready.", style="Panel.TLabel")
        self.status_text.pack(side=tk.LEFT)
        self.progress = ttk.Progressbar(bar, mode="indeterminate", length=160)
        self.progress.pack(side=tk.RIGHT)

    # --------------------------------------------------------------- plumbing
    def _attach_log(self):
        handler = _QueueLogHandler(self.ui_queue, self._append_log)
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S"))
        handler.setLevel(logging.INFO)
        logging.getLogger("note_taker").addHandler(handler)

    def _pump(self):
        try:
            while True:
                fn = self.ui_queue.get_nowait()
                try:
                    fn()
                except Exception as exc:  # never let a callback kill the pump
                    log.debug("ui callback error: %s", exc)
        except queue.Empty:
            pass
        self.root.after(100, self._pump)

    def _tick(self):
        if self.engine.is_running:
            elapsed = int(time.time() - self._start_time)
            h, rem = divmod(elapsed, 3600)
            m, s = divmod(rem, 60)
            self.timer_lbl.configure(text=f"{h:02d}:{m:02d}:{s:02d}")
        self.root.after(1000, self._tick)

    def _set_status(self, text: str):
        self.status_text.configure(text=text)

    def _append_log(self, msg: str):
        self.logbox.configure(state=tk.NORMAL)
        self.logbox.insert(tk.END, msg + "\n")
        self.logbox.see(tk.END)
        self.logbox.configure(state=tk.DISABLED)
        self._set_status(msg)

    def _run_async(self, label: str, fn, on_done=None):
        if self._busy:
            messagebox.showinfo("Note Taker", "Please wait for the current task to finish.")
            return
        self._busy = True
        self._set_status(label)
        self.progress.start(12)

        def worker():
            error = None
            result = None
            try:
                result = fn()
            except Exception as exc:
                error = exc
                log.error("%s failed: %s", label, exc)
            self.ui_queue.put(lambda: self._finish_async(label, error, result, on_done))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_async(self, label, error, result, on_done):
        self._busy = False
        self.progress.stop()
        if error:
            self._set_status(f"{label} — error: {error}")
            messagebox.showerror("Note Taker", f"{label} failed:\n{error}")
        else:
            self._set_status(f"{label} — done.")
        if on_done:
            try:
                on_done(error, result)
            except Exception as exc:
                log.debug("on_done error: %s", exc)

    # ----------------------------------------------------------- record state
    def _toggle(self):
        if self._busy:
            return
        if self.engine.is_running:
            self._stop_recording()
        else:
            self._start_recording()

    def _start_recording(self):
        self._save_settings(silent=True)
        self.transcript.configure(state=tk.NORMAL)
        self.transcript.delete("1.0", tk.END)
        self.transcript.configure(state=tk.DISABLED)
        self.config = Config.load()
        self.engine.config = self.config

        wkey = self.config.get("whisper_model", models.DEFAULT_WHISPER_MODEL)
        if not models.status()["whisper_exe"] or not models.have_whisper_model(wkey):
            messagebox.showinfo(
                "Note Taker",
                "The transcription engine isn't installed yet.\n\n"
                "Open the Setup tab and click “⬇ Download everything” "
                "to fetch the engine and model.")
            self.nb.select(3)  # Setup tab
            return

        def do_start():
            self.engine.start()
            self._start_time = time.time()
            return self.engine.session

        self._run_async("Starting recording", do_start)

    def _stop_recording(self):
        def do_stop():
            return self.engine.stop()

        def done(error, session):
            self._refresh_sessions()
            if session and not error:
                self._select_session_by_name(session.dir.name)
                self.nb.select(1)  # Sessions tab

        self._run_async("Stopping & summarizing", do_stop, on_done=done)

    def _update_state(self, running: bool):
        if running:
            self.status_lbl.configure(text="● Recording")
            self.record_btn.configure(text="■  Stop recording", bg=IDLE,
                                      activebackground=IDLE)
            sources = getattr(self.engine._capture, "active_sources", [])
            self.sources_lbl.configure(text="Sources: " + (", ".join(sources) or "none"))
        else:
            self.status_lbl.configure(text="○ Idle")
            self.record_btn.configure(text="●  Start recording", bg=ACCENT,
                                      activebackground=ACCENT)
            self.timer_lbl.configure(text="00:00:00")

    def _append_transcript(self, text: str):
        self.transcript.configure(state=tk.NORMAL)
        ts = time.strftime("%H:%M:%S")
        self.transcript.insert(tk.END, f"[{ts}] {text}\n")
        self.transcript.see(tk.END)
        self.transcript.configure(state=tk.DISABLED)

    # -------------------------------------------------------------- sessions
    def _refresh_sessions(self):
        self._sessions = list_sessions()
        self.sessions_list.delete(0, tk.END)
        for s in self._sessions:
            meta = s.read_meta()
            mark = "✓" if meta.get("summarized") else "·"
            self.sessions_list.insert(tk.END, f"{mark} {s.dir.name}")

    def _selected_session(self) -> Session | None:
        sel = self.sessions_list.curselection()
        if not sel or not getattr(self, "_sessions", None):
            return None
        return self._sessions[sel[0]]

    def _select_session_by_name(self, name: str):
        self._refresh_sessions()
        for i, s in enumerate(getattr(self, "_sessions", [])):
            if s.dir.name == name:
                self.sessions_list.selection_clear(0, tk.END)
                self.sessions_list.selection_set(i)
                self.sessions_list.see(i)
                self._on_session_select()
                break

    def _on_session_select(self):
        s = self._selected_session()
        if not s:
            return
        self._fill_text(self.sess_transcript, s.read_transcript() or "(empty)")
        summary = s.summary_path.read_text(encoding="utf-8") if s.summary_path.exists() \
            else "(no summary yet — use “(Re)summarize selected”)"
        self._fill_text(self.sess_summary, summary)

    def _fill_text(self, widget, content: str):
        widget.configure(state=tk.NORMAL)
        widget.delete("1.0", tk.END)
        widget.insert(tk.END, content)
        widget.configure(state=tk.DISABLED)

    def _summarize_selected(self):
        s = self._selected_session()
        if not s:
            messagebox.showinfo("Note Taker", "Select a session first.")
            return
        cfg = Config.load()
        cfg.set("summarizer.backend", self.sess_backend.get())

        def do():
            from .summarize import summarize_session
            return summarize_session(s, cfg)

        def done(error, path):
            if not error:
                self._on_session_select()
                self._refresh_sessions()

        self._run_async("Summarizing session", do, on_done=done)

    def _open_selected_session(self):
        s = self._selected_session()
        if s:
            _open_folder(s.dir)

    # --------------------------------------------------------------- settings
    def _load_settings_into_widgets(self):
        c = self.config
        code = c.get("language", "en")
        match = next((f"{n} ({cc})" for n, cc in LANGUAGES if cc == code), None)
        self.cmb_language.set(match or f"{code} ({code})")
        self.cmb_whisper.set(c.get("whisper_model", "small.en"))
        self.cmb_backend.set(c.get("summarizer.backend", "local"))
        self.cmb_llm.set(c.get("summarizer.local_model", "qwen2.5-3b-instruct"))
        self.var_mic.set(bool(c.get("audio.capture_mic", True)))
        self.var_sys.set(bool(c.get("audio.capture_system", True)))
        self.var_chunk.set(int(c.get("audio.chunk_seconds", 30)))
        self.var_keep_audio.set(bool(c.get("storage.keep_audio", False)))
        self.var_autosum.set(bool(c.get("auto_summarize_on_stop", True)))
        self._refresh_model_states()

    def _save_settings(self, silent: bool = False):
        c = self.config
        lang_disp = self.cmb_language.get()
        code = lang_disp.split("(")[-1].strip(") ") if "(" in lang_disp else lang_disp
        c.set("language", code)
        c.set("whisper_model", self.cmb_whisper.get())
        c.set("summarizer.backend", self.cmb_backend.get())
        c.set("summarizer.local_model", self.cmb_llm.get())
        c.set("audio.capture_mic", bool(self.var_mic.get()))
        c.set("audio.capture_system", bool(self.var_sys.get()))
        c.set("audio.chunk_seconds", int(self.var_chunk.get()))
        c.set("storage.keep_audio", bool(self.var_keep_audio.get()))
        c.set("auto_summarize_on_stop", bool(self.var_autosum.get()))
        c.save()
        self._refresh_model_states()
        if not silent:
            self._set_status("Settings saved.")

    def _refresh_model_states(self):
        wkey = self.cmb_whisper.get()
        self.lbl_whisper_state.configure(
            text="downloaded" if models.have_whisper_model(wkey) else "not downloaded")
        lkey = self.cmb_llm.get()
        self.lbl_llm_state.configure(
            text="downloaded" if models.have_llm_model(lkey) else "not downloaded")

    def _make_progress(self, label: str):
        """Return a throttled progress callback (safe to call from a worker
        thread) that updates the status bar with a live percentage."""
        state = {"last": -1}

        def cb(read: int, total: int):
            if total:
                pct = int(read * 100 / total)
                if pct == state["last"]:
                    return
                state["last"] = pct
                msg = f"{label}: {pct}%  ({human_size(read)} / {human_size(total)})"
            else:
                mb = read // (1024 * 1024)
                if mb == state["last"]:
                    return
                state["last"] = mb
                msg = f"{label}: {human_size(read)}"
            self.ui_queue.put(lambda m=msg: self._set_status(m))

        return cb

    def _download_selected_whisper(self):
        key = self.cmb_whisper.get()
        cb = self._make_progress(f"Downloading {key}")
        self._run_async(f"Downloading whisper model {key}",
                        lambda: models.download_whisper_model(key, progress_cb=cb),
                        on_done=lambda e, r: self._refresh_model_states())

    def _download_selected_llm(self):
        key = self.cmb_llm.get()
        cb = self._make_progress(f"Downloading {key}")
        self._run_async(f"Downloading LLM {key}",
                        lambda: models.download_llm_model(key, progress_cb=cb),
                        on_done=lambda e, r: self._refresh_model_states())

    # ------------------------------------------------------------------ setup
    def _maybe_prompt_setup(self):
        st = models.status()
        if not st["whisper_exe"] or not st["whisper_models"]:
            self.nb.select(3)  # Setup tab
            self._set_status("First-time setup: click “⬇ Download everything” to "
                             "install the engine and models.")

    def _install_everything(self):
        cfg = Config.load()
        wkey = cfg.get("whisper_model", models.DEFAULT_WHISPER_MODEL)
        lkey = cfg.get("summarizer.local_model", models.DEFAULT_LLM_MODEL)
        cb = self._make_progress("Setup")

        def do():
            from . import deps
            deps.bootstrap(whisper_model=wkey, llm_model=lkey, progress_cb=cb)
            return True

        self._run_async("Installing engine + models", do,
                        on_done=lambda e, r: self._refresh_setup_status())

    def _install_binaries(self):
        cb = self._make_progress("Binaries")

        def do():
            models.install_whisper_binary(progress_cb=cb)
            try:
                models.install_llama_binary(progress_cb=cb)
            except Exception as exc:
                log.warning("llama.cpp install failed: %s", exc)
            return True
        self._run_async("Installing engine binaries", do,
                        on_done=lambda e, r: self._refresh_setup_status())

    def _refresh_setup_status(self):
        st = models.status()
        lines = [
            f"whisper.cpp   : {st['whisper_exe'] or 'NOT INSTALLED'}",
            f"llama-server  : {st['llama_server_exe'] or 'NOT INSTALLED'}",
            f"whisper models: {', '.join(st['whisper_models']) or 'none'}",
            f"LLM models    : {', '.join(st['llm_models']) or 'none'}",
            f"install folder: {paths.ROOT}",
        ]
        self.setup_status.configure(text="\n".join(lines))

    # ------------------------------------------------------------------ close
    def _on_close(self):
        if self._closing:
            return
        if self.engine.is_running:
            if not messagebox.askyesno(
                    "Note Taker",
                    "A recording is in progress. Stop, summarize, and quit?"):
                return
            self._closing = True
            self._set_status("Finishing recording…")
            self.progress.start(12)

            def worker():
                try:
                    self.engine.stop()
                except Exception as exc:
                    log.error("stop on close failed: %s", exc)
                self.ui_queue.put(self.root.destroy)

            threading.Thread(target=worker, daemon=True).start()
        else:
            self.root.destroy()

    def run(self):
        log.info("Note Taker GUI started.")
        self.root.mainloop()


def main(config: Config | None = None) -> None:
    NoteTakerGUI(config).run()
