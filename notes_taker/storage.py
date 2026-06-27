"""Session storage: transcripts, summaries, audio, and metadata, all under the
install folder (data/sessions/<timestamp>/)."""
from __future__ import annotations

import json
import wave
from datetime import datetime
from pathlib import Path
from typing import Optional

from . import paths
from .util import get_logger

log = get_logger("notes_taker.storage")


class Session:
    def __init__(self, directory: Path):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.audio_dir = self.dir / "audio"
        self.transcript_path = self.dir / "transcript.txt"
        self.summary_path = self.dir / "summary.md"
        self.meta_path = self.dir / "metadata.json"

    # -- creation ----------------------------------------------------------
    @classmethod
    def create(cls, *, title: Optional[str] = None, config_snapshot: Optional[dict] = None,
               started_at: Optional[str] = None) -> "Session":
        started_at = started_at or datetime.now().strftime("%Y%m%d-%H%M%S")
        directory = paths.SESSIONS / started_at
        # Avoid collisions if two sessions start in the same second.
        suffix = 1
        base = directory
        while directory.exists():
            suffix += 1
            directory = base.with_name(f"{base.name}-{suffix}")
        session = cls(directory)
        session.audio_dir.mkdir(parents=True, exist_ok=True)
        session.write_meta({
            "title": title or f"Meeting {started_at}",
            "started_at": started_at,
            "ended_at": None,
            "config": config_snapshot or {},
            "chunks": 0,
            "summarized": False,
        })
        session.transcript_path.touch()
        log.info("New session: %s", session.dir)
        return session

    # -- metadata ----------------------------------------------------------
    def read_meta(self) -> dict:
        if self.meta_path.exists():
            try:
                return json.loads(self.meta_path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                return {}
        return {}

    def write_meta(self, meta: dict) -> None:
        self.meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n",
                                  encoding="utf-8")

    def update_meta(self, **fields) -> dict:
        meta = self.read_meta()
        meta.update(fields)
        self.write_meta(meta)
        return meta

    # -- transcript --------------------------------------------------------
    def append_transcript(self, text: str, *, timestamp: Optional[str] = None) -> None:
        text = (text or "").strip()
        if not text:
            return
        ts = timestamp or datetime.now().strftime("%H:%M:%S")
        with open(self.transcript_path, "a", encoding="utf-8") as f:
            f.write(f"[{ts}] {text}\n")
        meta = self.read_meta()
        meta["chunks"] = int(meta.get("chunks", 0)) + 1
        self.write_meta(meta)

    def read_transcript(self) -> str:
        if self.transcript_path.exists():
            return self.transcript_path.read_text(encoding="utf-8", errors="replace")
        return ""

    # -- summary -----------------------------------------------------------
    def save_summary(self, markdown: str) -> Path:
        self.summary_path.write_text(markdown, encoding="utf-8")
        self.update_meta(summarized=True)
        return self.summary_path

    # -- audio -------------------------------------------------------------
    # The kept recording is a single compact OGG/Vorbis file (~1/15th the size
    # of WAV). Older sessions may still have a WAV; both are recognised.
    OGG_NAME = "recording.ogg"
    WAV_NAME = "recording.wav"

    def existing_combined_audio(self) -> Optional[Path]:
        """The already-built combined recording (OGG preferred), or None."""
        for name in (self.OGG_NAME, self.WAV_NAME):
            p = self.dir / name
            if p.exists():
                return p
        return None

    def audio_chunks(self) -> list[Path]:
        if not self.audio_dir.exists():
            return []
        return sorted(self.audio_dir.glob("chunk_*.wav"))

    def has_audio(self) -> bool:
        """True if this session kept its audio (so it can be played back)."""
        return self.existing_combined_audio() is not None or bool(self.audio_chunks())

    def build_combined_audio(self) -> Optional[Path]:
        """Return one seekable recording for playback, building it from the raw
        WAV chunks if needed. Prefers a compact OGG/Vorbis file (falls back to
        WAV if the encoder is unavailable). Cached: rebuilt only when a chunk is
        newer. Returns None if no audio was kept for this session."""
        chunks = self.audio_chunks()
        existing = self.existing_combined_audio()
        if not chunks:
            return existing
        if existing is not None:
            newest = max(c.stat().st_mtime for c in chunks)
            if existing.stat().st_mtime >= newest:
                return existing
        try:
            return self._encode_ogg(chunks, self.dir / self.OGG_NAME)
        except Exception as exc:
            log.warning("OGG encode unavailable (%s); writing WAV instead.", exc)
        try:
            return self._concat_wav(chunks, self.dir / self.WAV_NAME)
        except (wave.Error, OSError) as exc:
            log.error("Could not combine audio for %s: %s", self.dir.name, exc)
            return None

    def consolidate_audio(self) -> Optional[Path]:
        """After recording: collapse the kept WAV chunks into a single compact
        OGG and delete the raw chunks (and the now-empty audio/ dir) to save
        space. Returns the combined recording, or None if there was no audio."""
        combined = self.build_combined_audio()
        if combined is None:
            return None
        for c in self.audio_chunks():
            try:
                c.unlink(missing_ok=True)
            except OSError:
                pass
        try:
            if self.audio_dir.exists() and not any(self.audio_dir.iterdir()):
                self.audio_dir.rmdir()
        except OSError:
            pass
        return combined

    def _encode_ogg(self, chunks: list[Path], dest: Path) -> Path:
        """Stream the WAV chunks into one OGG/Vorbis file (low memory)."""
        import numpy as np
        import soundfile as sf

        with wave.open(str(chunks[0]), "rb") as w0:
            rate, channels = w0.getframerate(), w0.getnchannels()
        tmp = dest.with_name(dest.name + ".tmp")
        with sf.SoundFile(str(tmp), mode="w", samplerate=rate, channels=channels,
                          format="OGG", subtype="VORBIS") as out:
            for c in chunks:
                with wave.open(str(c), "rb") as w:
                    data = w.readframes(w.getnframes())
                if data:
                    out.write(np.frombuffer(data, dtype="<i2"))
        tmp.replace(dest)
        # If an older WAV combine exists, drop it so we don't serve the big one.
        wav = self.dir / self.WAV_NAME
        try:
            wav.unlink(missing_ok=True)
        except OSError:
            pass
        return dest

    def _concat_wav(self, chunks: list[Path], dest: Path) -> Path:
        with wave.open(str(dest), "wb") as out:
            params_set = False
            for c in chunks:
                with wave.open(str(c), "rb") as w:
                    if not params_set:
                        out.setnchannels(w.getnchannels())
                        out.setsampwidth(w.getsampwidth())
                        out.setframerate(w.getframerate())
                        params_set = True
                    out.writeframes(w.readframes(w.getnframes()))
        return dest

    # -- helpers -----------------------------------------------------------
    def finalize(self) -> None:
        self.update_meta(ended_at=datetime.now().strftime("%Y%m%d-%H%M%S"))


def session_duration_seconds(meta: dict) -> Optional[int]:
    """Recording length in seconds from a session's metadata, or None when it
    can't be determined (missing or unparseable timestamps)."""
    fmt = "%Y%m%d-%H%M%S"
    try:
        start = datetime.strptime(meta.get("started_at"), fmt)
        end = datetime.strptime(meta.get("ended_at"), fmt)
    except (ValueError, TypeError):
        return None
    return max(0, int((end - start).total_seconds()))


def list_sessions() -> list[Session]:
    if not paths.SESSIONS.exists():
        return []
    dirs = sorted((d for d in paths.SESSIONS.iterdir() if d.is_dir()),
                  key=lambda d: d.name, reverse=True)
    return [Session(d) for d in dirs]


def latest_session() -> Optional[Session]:
    sessions = list_sessions()
    return sessions[0] if sessions else None


def resolve_session(ref: str) -> Optional[Session]:
    """Resolve a session by name, by full path, or 'latest'."""
    if ref in ("latest", "last"):
        return latest_session()
    p = Path(ref)
    if p.is_dir():
        return Session(p)
    candidate = paths.SESSIONS / ref
    if candidate.is_dir():
        return Session(candidate)
    return None
