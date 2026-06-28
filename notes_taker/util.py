"""Small stdlib-only helpers shared across the package.

Must not import third-party packages: install.py uses this before the
virtualenv dependencies are installed.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import time
import urllib.request
import urllib.error
import zipfile
from pathlib import Path
from typing import Iterable, Optional

_LOG_CONFIGURED = False

# On Windows, spawning a console-subsystem child (whisper.cpp, llama-server)
# from our windowed app flashes a console window each time — once per
# live-transcription chunk during recording, which is very distracting.
# CREATE_NO_WINDOW runs them with no console at all. No-op on POSIX.
NO_WINDOW_KWARGS: dict = (
    {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
)


def get_logger(name: str = "notes_taker") -> logging.Logger:
    global _LOG_CONFIGURED
    if not _LOG_CONFIGURED:
        root = logging.getLogger("notes_taker")
        # In a windowed exe / pythonw launch there is no console: sys.stderr is
        # None. Only attach a stream handler when we actually have a stream,
        # otherwise use a NullHandler so the GUI's own log handler is the sink.
        if sys.stderr is not None:
            handler = logging.StreamHandler(sys.stderr)
            handler.setFormatter(
                logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s",
                                  datefmt="%H:%M:%S"))
            root.addHandler(handler)
        else:
            root.addHandler(logging.NullHandler())
        level = os.environ.get("NOTES_TAKER_LOG", "INFO").upper()
        root.setLevel(getattr(logging, level, logging.INFO))
        _LOG_CONFIGURED = True
    return logging.getLogger(name)


log = get_logger()


def human_size(num_bytes: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(num_bytes) < 1024.0:
            return f"{num_bytes:3.1f} {unit}"
        num_bytes /= 1024.0
    return f"{num_bytes:.1f} PB"


_DEFAULT_HEADERS = {
    "User-Agent": "notes-taker/0.1 (+https://github.com/elevchyt/notes-taker)"
}


def http_json(url: str, headers: Optional[dict] = None, timeout: int = 30) -> dict:
    """GET a URL and parse JSON. Adds a GitHub token from env if available."""
    hdrs = dict(_DEFAULT_HEADERS)
    if headers:
        hdrs.update(headers)
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token and "api.github.com" in url:
        hdrs["Authorization"] = f"Bearer {token}"
        hdrs["X-GitHub-Api-Version"] = "2022-11-28"
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def download_file(url: str, dest: Path, *, desc: Optional[str] = None,
                  force: bool = False, headers: Optional[dict] = None,
                  progress_cb=None) -> Path:
    """Stream a download to ``dest`` with progress on stderr.

    Skips the download when the destination already exists (unless ``force``).
    Downloads to a ``.part`` file first, then atomically renames. If a partial
    ``.part`` exists, the download is **resumed** via an HTTP Range request so a
    slow/interrupted transfer is not restarted from scratch.

    ``progress_cb(read_bytes, total_bytes)`` is called as data arrives (used by
    the GUI to show live progress).
    """
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and not force:
        log.info("Already present: %s (%s)", dest.name, human_size(dest.stat().st_size))
        return dest

    label = desc or dest.name
    base_headers = dict(_DEFAULT_HEADERS)
    if headers:
        base_headers.update(headers)
    tmp = dest.with_suffix(dest.suffix + ".part")

    if force and tmp.exists():
        tmp.unlink()
    resume_from = tmp.stat().st_size if tmp.exists() else 0

    attempt_headers = dict(base_headers)
    if resume_from:
        attempt_headers["Range"] = f"bytes={resume_from}-"

    try:
        resp = urllib.request.urlopen(
            urllib.request.Request(url, headers=attempt_headers), timeout=60)
    except urllib.error.HTTPError as exc:
        if exc.code == 416 and resume_from:  # part >= remote size: restart clean
            tmp.unlink(missing_ok=True)
            resume_from = 0
            resp = urllib.request.urlopen(
                urllib.request.Request(url, headers=base_headers), timeout=60)
        else:
            raise

    start = time.time()
    with resp:
        status = getattr(resp, "status", 200) or 200
        if resume_from and status == 206:           # server honored the range
            mode, read = "ab", resume_from
            total = _content_range_total(resp) or (
                resume_from + int(resp.headers.get("Content-Length") or 0))
            log.info("Resuming %s from %s", label, human_size(resume_from))
        else:                                        # fresh (or range ignored)
            mode, read, resume_from = "wb", 0, 0
            total = int(resp.headers.get("Content-Length") or 0)
        block = 1024 * 256
        with open(tmp, mode) as f:
            while True:
                chunk = resp.read(block)
                if not chunk:
                    break
                f.write(chunk)
                read += len(chunk)
                _progress(label, read, total, start, resume_from)
                if progress_cb:
                    try:
                        progress_cb(read, total)
                    except Exception:
                        pass
    if sys.stderr is not None:
        sys.stderr.write("\n")
        sys.stderr.flush()
    tmp.replace(dest)
    return dest


def _content_range_total(resp) -> int:
    cr = resp.headers.get("Content-Range")  # e.g. "bytes 200-1023/1024"
    if cr and "/" in cr:
        try:
            return int(cr.rsplit("/", 1)[-1])
        except ValueError:
            return 0
    return 0


def _progress(label: str, read: int, total: int, start: float, read0: int = 0) -> None:
    if sys.stderr is None:   # windowed exe / pythonw: no console to write to
        return
    elapsed = max(time.time() - start, 1e-6)
    speed = (read - read0) / elapsed   # session bytes only, so resume speed is right
    if total:
        pct = read / total * 100
        bar_len = 28
        filled = int(bar_len * read / total)
        bar = "#" * filled + "-" * (bar_len - filled)
        msg = (f"\r  {label[:32]:32} [{bar}] {pct:5.1f}%  "
               f"{human_size(read)}/{human_size(total)}  {human_size(speed)}/s")
    else:
        msg = f"\r  {label[:32]:32} {human_size(read)}  {human_size(speed)}/s"
    sys.stderr.write(msg)
    sys.stderr.flush()


def extract_zip(zip_path: Path, dest_dir: Path) -> Path:
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(dest_dir)
    return dest_dir


def extract_tar(tar_path: Path, dest_dir: Path) -> Path:
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    with tarfile.open(tar_path) as tf:
        tf.extractall(dest_dir)
    return dest_dir


def extract_archive(path: Path, dest_dir: Path) -> Path:
    """Extract a .zip or .tar(.gz/.xz/.bz2) archive."""
    if str(path).lower().endswith(".zip"):
        return extract_zip(path, dest_dir)
    return extract_tar(path, dest_dir)


def make_executable(path: Path) -> None:
    """chmod +x on POSIX (no-op on Windows)."""
    if os.name == "nt":
        return
    try:
        mode = os.stat(path).st_mode
        os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    except OSError:
        pass


def lib_env(binary: Path) -> dict:
    """Environment for running a downloaded native binary, ensuring it can find
    its sibling shared libraries (LD_LIBRARY_PATH on Linux / nothing on Windows)."""
    env = dict(os.environ)
    if os.name != "nt":
        lib_dir = str(Path(binary).resolve().parent)
        existing = env.get("LD_LIBRARY_PATH", "")
        env["LD_LIBRARY_PATH"] = lib_dir + (os.pathsep + existing if existing else "")
    return env


def find_file(root: Path, names: Iterable[str]) -> Optional[Path]:
    """Find the first file matching any of ``names`` (case-insensitive) under root."""
    wanted = {n.lower() for n in names}
    for p in Path(root).rglob("*"):
        if p.is_file() and p.name.lower() in wanted:
            return p
    return None


def which(cmd: str) -> Optional[str]:
    return shutil.which(cmd)


def run(cmd, *, capture: bool = True, text: bool = True, input_text: Optional[str] = None,
        timeout: Optional[int] = None, check: bool = False, cwd: Optional[Path] = None,
        env: Optional[dict] = None):
    """Thin subprocess.run wrapper with sane defaults and quiet logging."""
    log.debug("run: %s", " ".join(str(c) for c in cmd))
    return subprocess.run(
        [str(c) for c in cmd],
        capture_output=capture,
        text=text,
        input=input_text,
        timeout=timeout,
        check=check,
        cwd=str(cwd) if cwd else None,
        env=env,
        **NO_WINDOW_KWARGS,
    )
