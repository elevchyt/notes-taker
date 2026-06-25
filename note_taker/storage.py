"""Session storage: transcripts, summaries, audio, and metadata, all under the
install folder (data/sessions/<timestamp>/)."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Optional

from . import paths
from .util import get_logger

log = get_logger("note_taker.storage")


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

    # -- helpers -----------------------------------------------------------
    def finalize(self) -> None:
        self.update_meta(ended_at=datetime.now().strftime("%Y%m%d-%H%M%S"))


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
