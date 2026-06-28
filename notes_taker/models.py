"""Model registry + dependency acquisition (binaries and model files).

stdlib-only so install.py can call this during bootstrap. Two kinds of assets:

  * Engine binaries: whisper.cpp and llama.cpp prebuilt Windows binaries are
    discovered dynamically from each project's GitHub Releases (robust against
    asset-name changes), downloaded, and unzipped under data/bin/.
  * Model files: whisper GGML models and an LLM GGUF, downloaded from
    Hugging Face into data/models/.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

from . import paths
from .util import (download_file, extract_archive, find_file, http_json,
                   human_size, make_executable, get_logger)

log = get_logger("notes_taker.models")

HF = "https://huggingface.co"
WHISPER_HF = f"{HF}/ggerganov/whisper.cpp/resolve/main"

# ---------------------------------------------------------------------------
# Whisper models. ``.en`` variants are English-only and a bit better/faster for
# English; the plain variants are multilingual (needed for Greek and others).
# ---------------------------------------------------------------------------
WHISPER_MODELS: dict[str, dict] = {
    "tiny.en":   {"file": "ggml-tiny.en.bin",   "size_mb": 75,   "multilingual": False},
    "tiny":      {"file": "ggml-tiny.bin",      "size_mb": 75,   "multilingual": True},
    "base.en":   {"file": "ggml-base.en.bin",   "size_mb": 142,  "multilingual": False},
    "base":      {"file": "ggml-base.bin",      "size_mb": 142,  "multilingual": True},
    "small.en":  {"file": "ggml-small.en.bin",  "size_mb": 466,  "multilingual": False},
    "small":     {"file": "ggml-small.bin",     "size_mb": 466,  "multilingual": True},
    "medium.en": {"file": "ggml-medium.en.bin", "size_mb": 1530, "multilingual": False},
    "medium":    {"file": "ggml-medium.bin",    "size_mb": 1530, "multilingual": True},
    "large-v3":  {"file": "ggml-large-v3.bin",  "size_mb": 3100, "multilingual": True},
    "large-v3-turbo": {"file": "ggml-large-v3-turbo.bin", "size_mb": 1620, "multilingual": True},
}

# Recommended multilingual model to fall back to when the user picks a non-English
# language but only has an English-only model selected.
DEFAULT_MULTILINGUAL = "small"

# ---------------------------------------------------------------------------
# Local summarization LLMs (GGUF for llama.cpp). Small, multilingual-capable
# instruct models that run on CPU.
# ---------------------------------------------------------------------------
LLM_MODELS: dict[str, dict] = {
    "qwen3.5-4b": {
        "file": "Qwen3.5-4B-Q4_K_M.gguf",
        "url": f"{HF}/unsloth/Qwen3.5-4B-GGUF/resolve/main/Qwen3.5-4B-Q4_K_M.gguf",
        "size_mb": 2740,
        "desc": "Qwen3.5 4B (hybrid MoE, 201 languages incl. Greek; thinking disabled)",
    },
    "qwen2.5-3b-instruct": {
        "file": "qwen2.5-3b-instruct-q4_k_m.gguf",
        "url": f"{HF}/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/main/qwen2.5-3b-instruct-q4_k_m.gguf",
        "size_mb": 1930,
        "desc": "Qwen2.5 3B Instruct (good multilingual incl. Greek)",
    },
    "qwen2.5-1.5b-instruct": {
        "file": "qwen2.5-1.5b-instruct-q4_k_m.gguf",
        "url": f"{HF}/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf",
        "size_mb": 1120,
        "desc": "Qwen2.5 1.5B Instruct (smaller/faster, lighter quality)",
    },
    "llama-3.2-3b-instruct": {
        "file": "Llama-3.2-3B-Instruct-Q4_K_M.gguf",
        "url": f"{HF}/bartowski/Llama-3.2-3B-Instruct-GGUF/resolve/main/Llama-3.2-3B-Instruct-Q4_K_M.gguf",
        "size_mb": 2020,
        "desc": "Llama 3.2 3B Instruct (strong English)",
    },
}

# base.en is the default: ~142 MB, fast to download, good enough for meetings.
# Upgrade to small/medium from the Settings tab for higher accuracy.
DEFAULT_WHISPER_MODEL = "base.en"
DEFAULT_LLM_MODEL = "qwen3.5-4b"


# ---------------------------------------------------------------------------
# Model file downloads
# ---------------------------------------------------------------------------
def whisper_model_path(key: str) -> Path:
    spec = WHISPER_MODELS.get(key)
    if not spec:
        raise KeyError(f"Unknown whisper model '{key}'. Known: {', '.join(WHISPER_MODELS)}")
    return paths.WHISPER_MODELS_DIR / spec["file"]


def llm_model_path(key: str) -> Path:
    spec = LLM_MODELS.get(key)
    if not spec:
        raise KeyError(f"Unknown LLM model '{key}'. Known: {', '.join(LLM_MODELS)}")
    return paths.LLM_MODELS_DIR / spec["file"]


def download_whisper_model(key: str, *, force: bool = False, progress_cb=None) -> Path:
    spec = WHISPER_MODELS.get(key)
    if not spec:
        raise KeyError(f"Unknown whisper model '{key}'.")
    dest = whisper_model_path(key)
    url = f"{WHISPER_HF}/{spec['file']}"
    log.info("Whisper model '%s' (~%s)", key, human_size(spec["size_mb"] * 1024 * 1024))
    return download_file(url, dest, desc=spec["file"], force=force, progress_cb=progress_cb)


def download_llm_model(key: str, *, force: bool = False, progress_cb=None) -> Path:
    spec = LLM_MODELS.get(key)
    if not spec:
        raise KeyError(f"Unknown LLM model '{key}'.")
    dest = llm_model_path(key)
    log.info("LLM model '%s' (~%s)", key, human_size(spec["size_mb"] * 1024 * 1024))
    return download_file(spec["url"], dest, desc=spec["file"], force=force,
                         progress_cb=progress_cb)


def have_whisper_model(key: str) -> bool:
    try:
        return whisper_model_path(key).exists()
    except KeyError:
        return False


def have_llm_model(key: str) -> bool:
    try:
        return llm_model_path(key).exists()
    except KeyError:
        return False


# ---------------------------------------------------------------------------
# Engine binaries via GitHub Releases
# ---------------------------------------------------------------------------
def _release_assets(repo: str, tag: str = "latest") -> tuple[str, list[dict]]:
    if tag == "latest":
        url = f"https://api.github.com/repos/{repo}/releases/latest"
    else:
        url = f"https://api.github.com/repos/{repo}/releases/tags/{tag}"
    data = http_json(url)
    return data.get("tag_name", tag), data.get("assets", [])


def _pick_asset(assets: list[dict], prefer: list[str], require: list[str],
                avoid: list[str]) -> Optional[dict]:
    """Pick the best-matching asset.

    ``require``: every regex must match the asset name.
    ``avoid``: assets matching any are skipped.
    ``prefer``: assets are ranked higher the more of these regexes they match.
    """
    candidates = []
    for a in assets:
        name = a.get("name", "")
        if not all(re.search(p, name, re.I) for p in require):
            continue
        if any(re.search(p, name, re.I) for p in avoid):
            continue
        score = sum(1 for p in prefer if re.search(p, name, re.I))
        candidates.append((score, len(name), a))
    if not candidates:
        return None
    # Highest preference score, then shortest name (plainest build).
    candidates.sort(key=lambda c: (-c[0], c[1]))
    return candidates[0][2]


# ---------------------------------------------------------------------------
# macOS: engine binaries come from Homebrew. Upstream whisper.cpp ships no
# runnable macOS CLI in its releases (only an xcframework), and the Homebrew
# builds are correctly linked (dylib rpaths resolved), so this is the robust
# path on macOS rather than guessing at a downloadable archive.
# ---------------------------------------------------------------------------
def _brew_path() -> Optional[str]:
    """Locate the Homebrew executable on PATH or in the standard prefixes."""
    found = shutil.which("brew")
    if found:
        return found
    for cand in ("/opt/homebrew/bin/brew", "/usr/local/bin/brew"):
        if os.path.exists(cand):
            return cand
    return None


def _brew_install(formula: str) -> None:
    """Install (or no-op if present) a Homebrew formula. Raises with a clear,
    actionable message if Homebrew is missing or the install fails."""
    brew = _brew_path()
    if not brew:
        raise RuntimeError(
            f"Homebrew is required to install '{formula}' on macOS but was not "
            "found. Install Homebrew from https://brew.sh and then run "
            f"'brew install {formula}'.")
    log.info("Installing '%s' via Homebrew (this can take a few minutes)...", formula)
    proc = subprocess.run([brew, "install", formula], capture_output=True, text=True)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[-500:]
        raise RuntimeError(f"'brew install {formula}' failed: {detail}")


def install_whisper_binary(*, repo: str = "ggml-org/whisper.cpp", tag: str = "latest",
                           force: bool = False, progress_cb=None) -> Path:
    """Provision the whisper.cpp CLI.

    Windows/Linux: download + extract the prebuilt release binary (zip / tar).
    macOS: install via Homebrew (``brew install whisper-cpp``), since upstream
    publishes no runnable macOS CLI binary."""
    existing = paths.whisper_exe()
    if existing and not force:
        log.info("whisper.cpp already installed: %s", existing)
        return existing

    if sys.platform == "darwin":
        _brew_install("whisper-cpp")
        exe = paths.whisper_exe()
        if not exe:
            raise RuntimeError(
                "Installed 'whisper-cpp' via Homebrew but could not locate the "
                "whisper-cli binary. Check 'brew --prefix whisper-cpp'.")
        log.info("whisper.cpp ready (Homebrew): %s", exe)
        return exe

    tag_name, assets = _release_assets(repo, tag)
    if os.name == "nt":
        asset = _pick_asset(assets, prefer=[r"bin-x64", r"x64"],
                            require=[r"\.zip$", r"(win|x64)"],
                            avoid=[r"cuda", r"hip", r"vulkan", r"arm64", r"sycl"])
    else:
        asset = _pick_asset(assets, prefer=[r"x64"],
                            require=[r"\.tar", r"(ubuntu|linux)", r"x64"],
                            avoid=[r"arm64", r"cuda", r"cublas", r"vulkan", r"sycl"])
    if not asset:
        raise RuntimeError(
            f"Could not find a prebuilt whisper.cpp asset for this OS in release "
            f"'{tag_name}' of {repo}. Unpack one manually into "
            f"{paths.WHISPER_BIN_DIR}. Available assets: "
            + ", ".join(a.get("name", "?") for a in assets))

    log.info("whisper.cpp %s -> %s", tag_name, asset["name"])
    arc = paths.WHISPER_BIN_DIR / asset["name"]
    download_file(asset["browser_download_url"], arc, desc=asset["name"],
                  force=force, progress_cb=progress_cb)
    extract_archive(arc, paths.WHISPER_BIN_DIR)
    exe = paths.whisper_exe()
    if not exe:
        raise RuntimeError(f"Extracted {asset['name']} but found no whisper-cli/main binary.")
    make_executable(exe)
    log.info("whisper.cpp ready: %s", exe)
    return exe


def install_llama_binary(*, repo: str = "ggml-org/llama.cpp", tag: str = "latest",
                         force: bool = False, progress_cb=None) -> Path:
    """Provision the llama.cpp binaries.

    Windows/Linux: download + extract the prebuilt CPU release (zip / tar).
    macOS: install via Homebrew (``brew install llama.cpp``) so the binaries are
    correctly linked against their dylibs."""
    existing = paths.llama_server_exe() or paths.llama_cli_exe()
    if existing and not force:
        log.info("llama.cpp already installed: %s", existing)
        return existing

    if sys.platform == "darwin":
        _brew_install("llama.cpp")
        exe = paths.llama_server_exe() or paths.llama_cli_exe()
        if not exe:
            raise RuntimeError(
                "Installed 'llama.cpp' via Homebrew but could not locate the "
                "llama-server binary. Check 'brew --prefix llama.cpp'.")
        log.info("llama.cpp ready (Homebrew): %s", exe)
        return exe

    tag_name, assets = _release_assets(repo, tag)
    if os.name == "nt":
        asset = _pick_asset(assets, prefer=[r"cpu", r"avx2", r"x64"],
                            require=[r"\.zip$", r"win", r"x64"],
                            avoid=[r"cuda", r"hip", r"vulkan", r"sycl", r"arm64", r"cudart"])
    else:
        asset = _pick_asset(assets, prefer=[r"x64"],
                            require=[r"\.tar", r"ubuntu", r"x64"],
                            avoid=[r"cuda", r"cudart", r"rocm", r"hip", r"vulkan",
                                   r"sycl", r"openvino", r"s390x", r"arm64", r"android"])
    if not asset:
        raise RuntimeError(
            f"Could not find a prebuilt llama.cpp CPU asset for this OS in release "
            f"'{tag_name}' of {repo}. Unpack one manually into "
            f"{paths.LLAMA_BIN_DIR}. Available assets: "
            + ", ".join(a.get("name", "?") for a in assets))

    log.info("llama.cpp %s -> %s", tag_name, asset["name"])
    arc = paths.LLAMA_BIN_DIR / asset["name"]
    download_file(asset["browser_download_url"], arc, desc=asset["name"],
                  force=force, progress_cb=progress_cb)
    extract_archive(arc, paths.LLAMA_BIN_DIR)
    exe = paths.llama_server_exe() or paths.llama_cli_exe()
    if not exe:
        raise RuntimeError(f"Extracted {asset['name']} but found no llama-server/llama-cli binary.")
    make_executable(exe)
    # Sibling binaries (llama-cli, etc.) and .so files also need +x.
    for sib in exe.parent.glob("llama-*"):
        make_executable(sib)
    log.info("llama.cpp ready: %s", exe)
    return exe


def status() -> dict:
    """Summary of what is installed, for `notes-taker doctor`."""
    return {
        "whisper_exe": str(paths.whisper_exe()) if paths.whisper_exe() else None,
        "llama_server_exe": str(paths.llama_server_exe()) if paths.llama_server_exe() else None,
        "llama_cli_exe": str(paths.llama_cli_exe()) if paths.llama_cli_exe() else None,
        "whisper_models": sorted(
            k for k in WHISPER_MODELS if have_whisper_model(k)
        ),
        "llm_models": sorted(k for k in LLM_MODELS if have_llm_model(k)),
    }
