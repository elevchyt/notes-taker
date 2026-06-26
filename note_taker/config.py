"""Configuration: defaults, load/save, and dotted get/set helpers."""
from __future__ import annotations

import copy
import json
from typing import Any

from . import paths

DEFAULT_CONFIG: dict[str, Any] = {
    # Spoken language: "en", "el" (Greek), any whisper language code, or "auto".
    "language": "en",
    # Whisper model key (see note_taker/models.py WHISPER_MODELS).
    "whisper_model": "base.en",
    "summarizer": {
        # local | claude | opencode | ollama
        "backend": "local",
        "local_model": "qwen2.5-3b-instruct",
        "claude_cmd": "claude",
        "opencode_cmd": "opencode",
        "ollama_model": "llama3.1:8b",
        # Extra instruction appended to every summarization prompt.
        "extra_instructions": "",
    },
    "audio": {
        "capture_mic": True,
        "capture_system": True,
        # null = system default device; otherwise a case-insensitive name substring.
        "mic_device": None,
        "system_device": None,
        # Seconds of audio per transcription chunk (lower = more real-time, more overhead).
        "chunk_seconds": 6,
    },
    "transcription": {
        # 0 = let whisper.cpp choose thread count.
        "threads": 0,
        # Translate non-English speech to English instead of transcribing verbatim.
        "translate": False,
    },
    "storage": {
        # Keep the recorded audio (consolidated to a compact OGG) so it can be
        # played back from a session. On by default.
        "keep_audio": True,
    },
    "sharing": {
        # Pastebin developer API key (https://pastebin.com/doc_api). Required to
        # share a session's notes. Empty = sharing is disabled.
        "pastebin_api_key": "",
    },
    # Summarize automatically when a recording session stops.
    "auto_summarize_on_stop": True,
    # Launch Note Taker automatically when you log in.
    "start_on_login": False,
}


def _deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


class Config:
    def __init__(self, data: dict | None = None):
        self.data = _deep_merge(DEFAULT_CONFIG, data or {})

    # -- dotted access -----------------------------------------------------
    def get(self, dotted: str, default: Any = None) -> Any:
        node: Any = self.data
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def set(self, dotted: str, value: Any) -> None:
        parts = dotted.split(".")
        node = self.data
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = value

    # -- persistence -------------------------------------------------------
    @classmethod
    def load(cls) -> "Config":
        if paths.CONFIG_PATH.exists():
            try:
                raw = json.loads(paths.CONFIG_PATH.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                raw = {}
        else:
            raw = {}
        return cls(raw)

    def save(self, path=None) -> None:
        path = path or paths.CONFIG_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.data, indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8")

    def to_json(self) -> str:
        return json.dumps(self.data, indent=2, ensure_ascii=False)


def write_example(path=None) -> None:
    path = path or paths.CONFIG_EXAMPLE_PATH
    path.write_text(json.dumps(DEFAULT_CONFIG, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8")


def coerce(value: str) -> Any:
    """Best-effort string -> typed value for `config set` from the CLI."""
    low = value.strip().lower()
    if low in ("true", "false"):
        return low == "true"
    if low in ("null", "none"):
        return None
    try:
        return int(value)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError:
        pass
    return value
