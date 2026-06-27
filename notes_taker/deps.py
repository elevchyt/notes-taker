"""Dependency bootstrap: engine binaries + model files + default config.

stdlib-only. Shared by install.py (after it builds the venv) and the
`notes-taker install` command. Does NOT manage the Python venv/pip itself.
"""
from __future__ import annotations

from . import paths, models
from .config import Config, write_example, DEFAULT_CONFIG
from .util import get_logger

log = get_logger("notes_taker.deps")


def prepare(whisper_model: str = models.DEFAULT_WHISPER_MODEL,
            llm_model: str = models.DEFAULT_LLM_MODEL) -> None:
    """Create data folders + default config WITHOUT downloading anything.

    Used by the installer so setup stays small; the actual engine binaries and
    model files are fetched later from inside the app (Setup tab)."""
    paths.ensure_dirs()
    ensure_config(whisper_model, llm_model)


def _multilingual_sibling(whisper_model: str) -> str | None:
    """The multilingual variant of an English-only whisper model (``base.en`` ->
    ``base``), or None if there is no such sibling (already multilingual, etc.)."""
    if not whisper_model.endswith(".en"):
        return None
    sibling = whisper_model[:-3]
    if models.WHISPER_MODELS.get(sibling, {}).get("multilingual"):
        return sibling
    return None


def ensure_config(whisper_model: str, llm_model: str) -> None:
    write_example()
    if not paths.CONFIG_PATH.exists():
        cfg = Config()
        cfg.set("whisper_model", whisper_model)
        cfg.set("summarizer.local_model", llm_model)
        cfg.save()
        log.info("Wrote default config: %s", paths.CONFIG_PATH)
    else:
        log.info("Config already exists: %s", paths.CONFIG_PATH)


def bootstrap(*, whisper_model: str = models.DEFAULT_WHISPER_MODEL,
              llm_model: str = models.DEFAULT_LLM_MODEL,
              skip_binaries: bool = False, skip_llm: bool = False,
              binaries_only: bool = False, force: bool = False,
              write_config: bool = True, progress_cb=None) -> None:
    paths.ensure_dirs()

    if not skip_binaries:
        log.info("== Installing whisper.cpp binary ==")
        models.install_whisper_binary(force=force, progress_cb=progress_cb)
        if not skip_llm:
            log.info("== Installing llama.cpp binary ==")
            try:
                models.install_llama_binary(force=force, progress_cb=progress_cb)
            except Exception as exc:
                log.warning("llama.cpp install failed (%s). Local summarization "
                            "won't work until binaries are present; you can still "
                            "use the claude/opencode backends.", exc)

    if not binaries_only:
        log.info("== Downloading whisper model '%s' ==", whisper_model)
        models.download_whisper_model(whisper_model, force=force, progress_cb=progress_cb)
        # Also fetch the multilingual sibling (e.g. base.en -> base) so switching
        # to a non-English language works offline without a separate download.
        sibling = _multilingual_sibling(whisper_model)
        if sibling:
            log.info("== Downloading multilingual model '%s' ==", sibling)
            try:
                models.download_whisper_model(sibling, force=force, progress_cb=progress_cb)
            except Exception as exc:
                log.warning("Could not download multilingual model '%s' (%s).",
                            sibling, exc)
        if not skip_llm:
            log.info("== Downloading LLM model '%s' ==", llm_model)
            try:
                models.download_llm_model(llm_model, force=force, progress_cb=progress_cb)
            except Exception as exc:
                log.warning("LLM model download failed (%s). You can retry with "
                            "`notes-taker models download %s`.", exc, llm_model)

    if write_config:
        ensure_config(whisper_model, llm_model)
    log.info("Bootstrap complete.")
