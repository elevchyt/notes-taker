"""whisper.cpp transcription wrapper."""
from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Optional

from . import paths, models
from .util import get_logger, run, lib_env

log = get_logger("notes_taker.transcribe")


class TranscriptionError(RuntimeError):
    pass


class WhisperTranscriber:
    def __init__(self, model_key: str, *, language: str = "en", threads: int = 0,
                 translate: bool = False):
        self.model_key = self._effective_model(model_key, language)
        self.language = language
        self.threads = threads
        self.translate = translate

        self.exe = paths.whisper_exe()
        if not self.exe:
            raise TranscriptionError(
                f"whisper.cpp binary not found under {paths.WHISPER_BIN_DIR}. "
                "Run the installer or `notes-taker install --binaries-only`.")
        self.model_path = models.whisper_model_path(self.model_key)
        if not self.model_path.exists():
            raise TranscriptionError(
                f"Whisper model '{self.model_key}' not downloaded "
                f"({self.model_path}). Run `notes-taker models download {self.model_key}`.")
        log.info("Transcriber ready: model=%s lang=%s exe=%s",
                 self.model_key, self.language, self.exe.name)

    @staticmethod
    def _effective_model(model_key: str, language: str) -> str:
        """If a non-English language is requested but an English-only model is
        selected, transparently substitute a multilingual model. Prefer the
        same-size sibling (e.g. ``base.en`` -> ``base``) so accuracy/speed stay
        comparable; fall back to the default multilingual model otherwise."""
        spec = models.WHISPER_MODELS.get(model_key)
        non_english = language not in ("en", "", None)
        if spec and non_english and not spec.get("multilingual", False):
            sibling = model_key[:-3] if model_key.endswith(".en") else None
            if sibling and models.WHISPER_MODELS.get(sibling, {}).get("multilingual"):
                fallback = sibling
            else:
                fallback = models.DEFAULT_MULTILINGUAL
            log.warning("Model '%s' is English-only but language is '%s'; using '%s'.",
                        model_key, language, fallback)
            return fallback
        return model_key

    def transcribe_file(self, wav_path: Path) -> str:
        wav_path = Path(wav_path)
        if not wav_path.exists():
            raise TranscriptionError(f"Audio file not found: {wav_path}")

        with tempfile.TemporaryDirectory(prefix="nt_whisper_") as tmp:
            out_prefix = Path(tmp) / "out"
            cmd = [
                self.exe,
                "-m", self.model_path,
                "-f", wav_path,
                "-l", (self.language or "auto"),
                "-otxt",
                "-of", out_prefix,
                "-nt",          # no per-line timestamps in the text output
                "-np",          # no progress prints
            ]
            if self.threads and self.threads > 0:
                cmd += ["-t", str(self.threads)]
            if self.translate:
                cmd += ["-tr"]

            proc = run(cmd, capture=True, text=True, timeout=3600, env=lib_env(self.exe))
            if proc.returncode != 0:
                raise TranscriptionError(
                    f"whisper.cpp failed (code {proc.returncode}): "
                    f"{(proc.stderr or '').strip()[-500:]}")

            txt_file = out_prefix.with_suffix(".txt")
            if txt_file.exists():
                text = txt_file.read_text(encoding="utf-8", errors="replace")
            else:
                # Some builds print only to stdout.
                text = proc.stdout or ""
        return text.strip()
