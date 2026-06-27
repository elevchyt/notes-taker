"""The recording engine: orchestrates capture -> transcribe -> store -> summarize."""
from __future__ import annotations

import json
import os
import queue
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from . import paths
from .config import Config
from .storage import Session
from .util import get_logger

log = get_logger("notes_taker.engine")

_SENTINEL = object()


class Engine:
    # Recordings shorter than this are treated as accidental and discarded
    # entirely (no transcript, no summary, no saved session) on stop.
    MIN_RECORDING_SECONDS = 6.0

    def __init__(self, config: Config):
        self.config = config
        self.session: Optional[Session] = None
        self._running = False
        self._start_time: float = 0.0
        self._capture = None
        self._transcriber = None
        self._queue: "queue.Queue" = queue.Queue()
        self._worker: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self.last_text: str = ""
        # Optional UI hooks
        self.on_state: Optional[Callable[[bool], None]] = None
        self.on_transcript: Optional[Callable[[str], None]] = None

    # -- properties --------------------------------------------------------
    @property
    def is_running(self) -> bool:
        return self._running

    # -- lifecycle ---------------------------------------------------------
    def start(self, title: Optional[str] = None) -> Session:
        with self._lock:
            if self._running:
                raise RuntimeError("Engine is already running.")
            paths.ensure_dirs()

            # Lazy imports: heavy deps only needed when actually recording.
            from .audio import AudioCapture
            from .transcribe import WhisperTranscriber

            self.session = Session.create(
                title=title,
                config_snapshot={
                    "language": self.config.get("language"),
                    "whisper_model": self.config.get("whisper_model"),
                    "summarizer": self.config.get("summarizer.backend"),
                },
            )

            self._transcriber = WhisperTranscriber(
                self.config.get("whisper_model", "small.en"),
                language=self.config.get("language", "en"),
                threads=int(self.config.get("transcription.threads", 0) or 0),
                translate=bool(self.config.get("transcription.translate", False)),
            )

            self._queue = queue.Queue()
            self._worker = threading.Thread(target=self._transcribe_loop,
                                            name="nt-transcribe", daemon=True)
            self._worker.start()

            self._capture = AudioCapture(
                self.session.audio_dir,
                on_chunk=self._enqueue_chunk,
                capture_mic=bool(self.config.get("audio.capture_mic", True)),
                capture_system=bool(self.config.get("audio.capture_system", True)),
                mic_device=self.config.get("audio.mic_device"),
                system_device=self.config.get("audio.system_device"),
                chunk_seconds=float(self.config.get("audio.chunk_seconds", 30)),
            )
            self._capture.start()
            self._running = True
            self._start_time = time.time()
            self._clear_stop_flag()
            self._write_status()

        log.info("Recording started -> %s", self.session.dir)
        if self.on_state:
            self.on_state(True)
        return self.session

    def _enqueue_chunk(self, path: Path) -> None:
        self._queue.put(path)

    def _transcribe_loop(self) -> None:
        keep_audio = bool(self.config.get("storage.keep_audio", False))
        while True:
            item = self._queue.get()
            if item is _SENTINEL:
                self._queue.task_done()
                break
            path: Path = item
            try:
                text = self._transcriber.transcribe_file(path)
                if text:
                    self.session.append_transcript(text)
                    self.last_text = text
                    if self.on_transcript:
                        self.on_transcript(text)
                    self._write_status()
            except Exception as exc:
                log.error("Transcription failed for %s: %s", path.name, exc)
            finally:
                if not keep_audio:
                    try:
                        path.unlink(missing_ok=True)
                    except OSError:
                        pass
                self._queue.task_done()

    def stop(self, *, summarize: Optional[bool] = None) -> Optional[Session]:
        with self._lock:
            if not self._running:
                return None
            log.info("Stopping recording...")
            if self._capture:
                self._capture.stop()        # flushes the final chunk into the queue
            self._queue.put(_SENTINEL)
            if self._worker:
                self._worker.join(timeout=600)
            session = self.session
            if session:
                session.finalize()
            self._running = False
            duration = (time.time() - self._start_time) if self._start_time else 0.0
            self._start_time = 0.0
            self._clear_status()

        if self.on_state:
            self.on_state(False)

        # Discard accidental, too-short recordings entirely (no saved session).
        if session and duration < self.MIN_RECORDING_SECONDS:
            log.info("Discarding short recording (%.1fs < %.0fs): %s",
                     duration, self.MIN_RECORDING_SECONDS, session.dir.name)
            try:
                shutil.rmtree(session.dir, ignore_errors=True)
            except OSError as exc:
                log.warning("Could not remove discarded session %s: %s",
                            session.dir.name, exc)
            self.session = None
            log.info("Recording discarded (too short).")
            return None

        # Collapse the kept WAV chunks into one compact OGG (and drop the raw
        # chunks) so saved recordings are ~1/15th the size.
        if session and bool(self.config.get("storage.keep_audio", False)):
            try:
                ogg = session.consolidate_audio()
                if ogg:
                    log.info("Saved compact recording: %s", ogg.name)
            except Exception as exc:
                log.error("Could not consolidate audio: %s", exc)

        do_summary = (self.config.get("auto_summarize_on_stop", True)
                      if summarize is None else summarize)
        if session and do_summary:
            self._summarize(session)
        log.info("Recording stopped -> %s", session.dir if session else "?")
        return session

    def _summarize(self, session: Session) -> None:
        from .summarize import summarize_session, SummarizationError
        try:
            log.info("Summarizing session %s ...", session.dir.name)
            path = summarize_session(session, self.config)
            log.info("Summary written: %s", path)
        except SummarizationError as exc:
            log.error("Summarization failed: %s", exc)
        except Exception as exc:
            log.error("Unexpected summarization error: %s", exc)

    # -- status / IPC ------------------------------------------------------
    def _write_status(self) -> None:
        paths.RUN_DIR.mkdir(parents=True, exist_ok=True)
        status = {
            "running": self._running,
            "pid": os.getpid(),
            "session": self.session.dir.name if self.session else None,
            "session_dir": str(self.session.dir) if self.session else None,
            "sources": getattr(self._capture, "active_sources", []),
            "last_text": self.last_text[-300:],
            "updated_at": datetime.now().isoformat(timespec="seconds"),
        }
        try:
            paths.STATUS_FILE.write_text(json.dumps(status, indent=2, ensure_ascii=False),
                                         encoding="utf-8")
            paths.PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
        except OSError:
            pass

    def _clear_status(self) -> None:
        for p in (paths.STATUS_FILE, paths.PID_FILE):
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass

    def _clear_stop_flag(self) -> None:
        try:
            paths.STOP_FLAG.unlink(missing_ok=True)
        except OSError:
            pass

    # -- used by `notes-taker start` foreground loop ------------------------
    def wait_until_stopped(self, poll: float = 0.5) -> None:
        """Block until a stop flag appears (from `notes-taker stop`) or Ctrl+C."""
        import time
        try:
            while self._running:
                if paths.STOP_FLAG.exists():
                    break
                time.sleep(poll)
        except KeyboardInterrupt:
            pass


def read_status() -> Optional[dict]:
    if paths.STATUS_FILE.exists():
        try:
            return json.loads(paths.STATUS_FILE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None
    return None


def request_stop() -> bool:
    """Signal a foreground `notes-taker start` process to stop. Returns True if a
    running engine was found."""
    status = read_status()
    paths.RUN_DIR.mkdir(parents=True, exist_ok=True)
    paths.STOP_FLAG.write_text(datetime.now().isoformat(), encoding="utf-8")
    return bool(status and status.get("running"))
