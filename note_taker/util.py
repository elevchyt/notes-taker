"""Small stdlib-only helpers shared across the package.

Must not import third-party packages: install.py uses this before the
virtualenv dependencies are installed.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import urllib.error
import zipfile
from pathlib import Path
from typing import Iterable, Optional

_LOG_CONFIGURED = False


def get_logger(name: str = "note_taker") -> logging.Logger:
    global _LOG_CONFIGURED
    if not _LOG_CONFIGURED:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s",
                              datefmt="%H:%M:%S")
        )
        root = logging.getLogger("note_taker")
        root.addHandler(handler)
        level = os.environ.get("NOTE_TAKER_LOG", "INFO").upper()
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
    "User-Agent": "note-taker/0.1 (+https://github.com/elevchyt/note-taker)"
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
                  force: bool = False, headers: Optional[dict] = None) -> Path:
    """Stream a download to ``dest`` with a simple progress bar on stderr.

    Skips the download when the destination already exists (unless ``force``).
    Downloads to a ``.part`` file first, then atomically renames.
    """
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and not force:
        log.info("Already present: %s (%s)", dest.name, human_size(dest.stat().st_size))
        return dest

    label = desc or dest.name
    hdrs = dict(_DEFAULT_HEADERS)
    if headers:
        hdrs.update(headers)
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers=hdrs)

    start = time.time()
    with urllib.request.urlopen(req, timeout=60) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        read = 0
        block = 1024 * 256
        with open(tmp, "wb") as f:
            while True:
                chunk = resp.read(block)
                if not chunk:
                    break
                f.write(chunk)
                read += len(chunk)
                _progress(label, read, total, start)
    sys.stderr.write("\n")
    sys.stderr.flush()
    tmp.replace(dest)
    return dest


def _progress(label: str, read: int, total: int, start: float) -> None:
    elapsed = max(time.time() - start, 1e-6)
    speed = read / elapsed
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
        timeout: Optional[int] = None, check: bool = False, cwd: Optional[Path] = None):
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
    )
