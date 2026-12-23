"""Transcript summarization.

Backends:
  * local    - llama.cpp (llama-server, OpenAI-compatible) running a local GGUF.
               100% offline. This is the default.
  * claude   - offload to the Claude Code CLI (`claude -p`, transcript on stdin).
  * opencode - offload to the OpenCode CLI (`opencode run`).
  * ollama   - offload to a local Ollama daemon (`ollama run <model>`).
"""
from __future__ import annotations

import json
import re
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional

from . import paths, models
from .util import get_logger, run, which, lib_env, NO_WINDOW_KWARGS

log = get_logger("notes_taker.summarize")

LANG_NAMES = {
    "en": "English", "el": "Greek", "es": "Spanish", "fr": "French",
    "de": "German", "it": "Italian", "pt": "Portuguese", "ru": "Russian",
    "zh": "Chinese", "ja": "Japanese", "nl": "Dutch", "tr": "Turkish",
}


class SummarizationError(RuntimeError):
    pass


# Reasoning models (Qwen3.x, etc.) emit a "<think> ... </think>" block before
# the actual answer. We ask the server to disable it, but strip it defensively
# in case a model/template ignores the flag — otherwise it leaks into the notes.
_THINK_RE = re.compile(r"<think>.*?</think>\s*", re.DOTALL | re.IGNORECASE)


def _strip_reasoning(text: str) -> str:
    text = _THINK_RE.sub("", text)
    # Some chat templates pre-fill the opening "<think>", so only the closing
    # tag appears in the output. Drop everything up to the final "</think>".
    idx = text.lower().rfind("</think>")
    if idx != -1:
        text = text[idx + len("</think>"):]
    return text.strip()


def _language_clause(language: Optional[str]) -> str:
    if not language or language in ("auto",):
        return "the same language as the transcript"
    return LANG_NAMES.get(language, f"the language with ISO code '{language}'")


def notes_language(transcript: str, setting: Optional[str]) -> Optional[str]:
    """The language to write the notes in. A transcript that is mostly in Greek
    letters is Greek, whatever the setting says: with "auto", small models drift
    into English."""
    letters = sum(c.isalpha() for c in transcript)
    greek = sum("\u0370" <= c <= "\u03ff" or "\u1f00" <= c <= "\u1fff"
                for c in transcript)
    return "el" if letters and greek * 2 > letters else setting


SYSTEM_PROMPT = (
    "You are an expert meeting-notes assistant. You produce clear, accurate, "
    "well-structured notes and never invent facts that are not in the transcript."
)


# Greek is asked for in Greek: given English instructions, small models answer with
# English headings and miss decisions and tasks.
SYSTEM_PROMPT_EL = (
    "Είσαι έμπειρος βοηθός που κρατά πρακτικά συναντήσεων. Γράφεις σαφείς, "
    "ακριβείς και καλά οργανωμένες σημειώσεις και δεν επινοείς ποτέ "
    "στοιχεία που δεν υπάρχουν στο κείμενο."
)
PROMPT_EL = (
    "Γράψε στα ελληνικά τις σημειώσεις της παρακάτω συνάντησης. Το "
    "κείμενο προέρχεται από αυτόματη αναγνώριση ομιλίας και μπορεί να "
    "έχει λάθη· κατάλαβε τι εννοεί ο ομιλητής όπου είναι λογικό, αλλά "
    "μην επινοείς λεπτομέρειες.\n\n"
    "Χρησιμοποίησε Markdown με ακριβώς αυτές τις ενότητες, με αυτή τη σειρά:\n\n"
    "## Περίληψη\nΕπισκόπηση της συνάντησης σε 2-4 προτάσεις.\n\n"
    "## Κύρια σημεία\nΛίστα με τα θέματα, τα στοιχεία και τους αριθμούς που "
    "αναφέρθηκαν.\n\n"
    "## Αποφάσεις\nΛίστα με όσα συμφωνήθηκαν ή αποφασίστηκαν. Αν δεν "
    "αποφασίστηκε τίποτα, γράψε «Καμία».\n\n"
    "## Ενέργειες\nΜία γραμμή «- [ ]» για κάθε εργασία που ανέλαβε κάποιος: τι "
    "θα κάνει, ποιος και μέχρι πότε. Αν δεν υπάρχουν, γράψε «Καμία».\n\n"
    "## Ανοιχτά ζητήματα\nΛίστα με όσα έμειναν αναπάντητα ή θα συζητηθούν "
    "αργότερα. Αν δεν υπάρχουν, γράψε «Κανένα»."
)


def system_prompt(language: Optional[str]) -> str:
    return SYSTEM_PROMPT_EL if language == "el" else SYSTEM_PROMPT


def build_prompt(transcript: str, language: Optional[str], extra: str = "") -> str:
    if language == "el":
        steering = (
            "\n\nΣΗΜΑΝΤΙΚΟ: ο χρήστης έδωσε τις παρακάτω οδηγίες. Ακολούθησέ τις πιστά, "
            f"καλύπτοντας όμως όλες τις ενότητες:\n{extra.strip()}"
            if extra.strip() else ""
        )
        return f"{PROMPT_EL}{steering}\n\n--- TRANSCRIPT ---\n{transcript.strip()}\n"
    lang = _language_clause(language)
    extra_block = (
        "\n\nIMPORTANT — the user provided the following steering instructions. "
        "Follow them closely and emphasize the themes they call out (while still "
        "covering every required section):\n"
        f"{extra.strip()}"
        if extra.strip() else ""
    )
    return (
        "Summarize the following meeting transcript. It was produced by automatic "
        "speech recognition and may contain recognition errors; infer the intended "
        "meaning where reasonable but do not fabricate details.\n\n"
        f"Write the notes in {lang}. Use Markdown with exactly these sections:\n\n"
        "## Summary\nA 2-4 sentence overview of the meeting.\n\n"
        "## Key Points\n- The main topics, facts, and information discussed.\n\n"
        "## Decisions\n- Decisions that were made (write \"None recorded\" if none).\n\n"
        "## Action Items\n- [ ] Task — owner (if mentioned) — due date (if mentioned)\n\n"
        "## Open Questions\n- Unresolved questions or follow-ups (write \"None\" if none)."
        f"{extra_block}\n\n--- TRANSCRIPT ---\n{transcript.strip()}\n"
    )


# ---------------------------------------------------------------------------
# Local backend: llama.cpp server
# ---------------------------------------------------------------------------
def _free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _post_json(url: str, payload: dict, timeout: int = 600) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


class _LlamaServer:
    def __init__(self, model_path: Path, *, ctx: int = 8192, threads: int = 0):
        self.exe = paths.llama_server_exe()
        if not self.exe:
            raise SummarizationError(
                f"llama-server not found under {paths.LLAMA_BIN_DIR}. Run the "
                "installer or `notes-taker install --binaries-only`.")
        self.model_path = Path(model_path)
        if not self.model_path.exists():
            raise SummarizationError(f"LLM model not found: {self.model_path}")
        self.ctx = ctx
        self.threads = threads
        self.port = _free_port()
        self.base = f"http://127.0.0.1:{self.port}"
        self.proc: Optional[subprocess.Popen] = None

    def __enter__(self) -> "_LlamaServer":
        cmd = [str(self.exe), "-m", str(self.model_path),
               "--host", "127.0.0.1", "--port", str(self.port), "-c", str(self.ctx)]
        if self.threads and self.threads > 0:
            cmd += ["-t", str(self.threads)]
        paths.LOG_DIR.mkdir(parents=True, exist_ok=True)
        self._log = open(paths.LOG_DIR / "llama-server.log", "a", encoding="utf-8")
        log.info("Starting llama-server on port %d (loading model, may take a while)...",
                 self.port)
        self.proc = subprocess.Popen(cmd, stdout=self._log, stderr=subprocess.STDOUT,
                                     env=lib_env(self.exe), **NO_WINDOW_KWARGS)
        self._wait_ready()
        return self

    def _wait_ready(self, timeout: float = 300.0) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.proc and self.proc.poll() is not None:
                raise SummarizationError(
                    "llama-server exited during startup; see "
                    f"{paths.LOG_DIR / 'llama-server.log'}")
            try:
                req = urllib.request.Request(self.base + "/health")
                with urllib.request.urlopen(req, timeout=3) as resp:
                    if resp.status == 200:
                        body = json.loads(resp.read().decode("utf-8"))
                        if body.get("status") in ("ok", "no slot available"):
                            log.info("llama-server ready")
                            return
            except (urllib.error.URLError, urllib.error.HTTPError, ConnectionError, OSError):
                pass
            time.sleep(1.0)
        raise SummarizationError("llama-server did not become ready in time.")

    def chat(self, prompt: str, *, system: str = SYSTEM_PROMPT, max_tokens: int = 1400, temperature: float = 0.3) -> str:
        payload = {
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
            # Keep reasoning models (Qwen3.x) in non-thinking mode so the output
            # is clean notes, not a "<think>" trace. Ignored by models that have
            # no such template kwarg.
            "chat_template_kwargs": {"enable_thinking": False},
        }
        data = _post_json(self.base + "/v1/chat/completions", payload, timeout=900)
        return _strip_reasoning(data["choices"][0]["message"]["content"])

    def __exit__(self, *exc) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if getattr(self, "_log", None):
            self._log.close()


def _summarize_local(transcript: str, language: str, llm_key: str, threads: int,
                     extra: str) -> str:
    model_path = models.llm_model_path(llm_key)
    prompt = build_prompt(transcript, language, extra)
    with _LlamaServer(model_path, threads=threads) as server:
        return server.chat(prompt, system=system_prompt(language))


# ---------------------------------------------------------------------------
# Offload backends (agent CLIs / ollama)
# ---------------------------------------------------------------------------
def _summarize_claude(transcript: str, language: str, cmd: str, extra: str) -> str:
    exe = which(cmd) or cmd
    instructions = build_prompt("", language, extra).split("--- TRANSCRIPT ---")[0].strip()
    proc = run([exe, "-p", instructions], capture=True, text=True,
               input_text=transcript, timeout=900)
    if proc.returncode != 0:
        raise SummarizationError(
            f"Claude Code CLI failed (code {proc.returncode}): "
            f"{(proc.stderr or '').strip()[-300:]}")
    return (proc.stdout or "").strip()


def _summarize_opencode(transcript: str, language: str, cmd: str, extra: str) -> str:
    exe = which(cmd) or cmd
    prompt = build_prompt(transcript, language, extra)
    proc = run([exe, "run", prompt], capture=True, text=True, timeout=900)
    if proc.returncode != 0:
        raise SummarizationError(
            f"OpenCode CLI failed (code {proc.returncode}): "
            f"{(proc.stderr or '').strip()[-300:]}")
    return (proc.stdout or "").strip()


def _summarize_ollama(transcript: str, language: str, cmd: str, model: str,
                      extra: str) -> str:
    exe = which(cmd) or cmd
    prompt = build_prompt(transcript, language, extra)
    proc = run([exe, "run", model], capture=True, text=True,
               input_text=prompt, timeout=900)
    if proc.returncode != 0:
        raise SummarizationError(
            f"Ollama failed (code {proc.returncode}): "
            f"{(proc.stderr or '').strip()[-300:]}")
    return _strip_reasoning(proc.stdout or "")


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------
def summarize(transcript: str, config) -> str:
    transcript = (transcript or "").strip()
    if not transcript:
        raise SummarizationError("Transcript is empty; nothing to summarize.")

    backend = config.get("summarizer.backend", "local")
    language = notes_language(transcript, config.get("language", "en"))
    extra = config.get("summarizer.extra_instructions", "") or ""
    threads = int(config.get("transcription.threads", 0) or 0)
    log.info("Summarizing transcript (%d chars) with backend '%s'", len(transcript), backend)

    if backend == "local":
        return _summarize_local(
            transcript, language, config.get("summarizer.local_model", models.DEFAULT_LLM_MODEL),
            threads, extra)
    if backend == "claude":
        return _summarize_claude(transcript, language,
                                 config.get("summarizer.claude_cmd", "claude"), extra)
    if backend == "opencode":
        return _summarize_opencode(transcript, language,
                                   config.get("summarizer.opencode_cmd", "opencode"), extra)
    if backend == "ollama":
        return _summarize_ollama(transcript, language,
                                 config.get("summarizer.opencode_cmd", "ollama") or "ollama",
                                 config.get("summarizer.ollama_model", "llama3.1:8b"), extra)
    raise SummarizationError(f"Unknown summarizer backend: {backend}")


def summarize_session(session, config) -> Path:
    """Summarize a stored session's transcript and write summary.md."""
    transcript = session.read_transcript()
    summary = summarize(transcript, config)
    header = f"# Meeting Notes\n\n_Session: {session.dir.name}_\n\n"
    return session.save_summary(header + summary + "\n")
