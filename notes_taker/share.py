"""Share a session's notes to Pastebin.

Uses Pastebin's public POST API (https://pastebin.com/doc_api), which needs a
free *developer API key*. We create an unlisted paste and return its raw URL
(``/raw/<key>``) so recipients see the plain notes without the Pastebin UI.

stdlib-only (urllib), consistent with the rest of the package.
"""
from __future__ import annotations

import urllib.error
import urllib.parse
import urllib.request

from .util import get_logger

log = get_logger("notes_taker.share")

PASTEBIN_API = "https://pastebin.com/api/api_post.php"


class ShareError(RuntimeError):
    """A paste could not be created. ``str(exc)`` is safe to show the user."""


def share_to_pastebin(text: str, *, api_key: str, title: str = "",
                      private: int = 1, expire: str = "N",
                      fmt: str = "text") -> dict:
    """Create a paste and return ``{"url", "raw_url", "key"}``.

    ``private``: 0=public, 1=unlisted (default), 2=private (needs a user key).
    ``expire``: Pastebin code, e.g. ``N`` (never), ``1H``, ``1D``, ``1W``, ``1M``.
    Raises :class:`ShareError` with a user-facing message on any failure.
    """
    text = (text or "").strip()
    if not text:
        raise ShareError("Nothing to share — this session has no notes yet.")
    if not (api_key or "").strip():
        raise ShareError("Pastebin API key is not set. Add it in Settings → Sharing.")

    data = {
        "api_dev_key": api_key.strip(),
        "api_option": "paste",
        "api_paste_code": text,
        "api_paste_private": str(private),
        "api_paste_expire_date": expire,
        "api_paste_format": fmt,
    }
    if title:
        data["api_paste_name"] = title[:100]

    body = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(
        PASTEBIN_API, data=body,
        headers={"User-Agent": "notes-taker/0.1",
                 "Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            result = resp.read().decode("utf-8", errors="replace").strip()
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace").strip()
        except Exception:
            pass
        raise ShareError(_friendly(detail) if detail
                         else f"Pastebin returned HTTP {exc.code}.") from exc
    except urllib.error.URLError as exc:
        raise ShareError(f"Could not reach Pastebin: {exc.reason}") from exc

    # Success → the paste URL; failure → "Bad API request, <reason>".
    if not result.lower().startswith("http"):
        raise ShareError(_friendly(result))

    key = result.rstrip("/").rsplit("/", 1)[-1]
    return {"url": result, "raw_url": f"https://pastebin.com/raw/{key}", "key": key}


def _friendly(msg: str) -> str:
    """Map Pastebin's raw error strings to clearer, actionable messages."""
    low = (msg or "").lower()
    if "invalid api_dev_key" in low:
        return "Invalid Pastebin API key. Check it in Settings → Sharing."
    if "api_paste_format" in low:
        return "Pastebin rejected the paste format. Please try again."
    if "ip" in low and ("blocked" in low or "blacklist" in low):
        return "Your IP is temporarily blocked by Pastebin. Try again later."
    if "maximum number" in low or "limit" in low:
        return "Pastebin paste limit reached for this account."
    if "empty" in low:
        return "Nothing to share — the notes are empty."
    # Strip Pastebin's "Bad API request, " prefix for a cleaner toast.
    cleaned = (msg or "").strip()
    prefix = "bad api request,"
    if cleaned.lower().startswith(prefix):
        cleaned = cleaned[len(prefix):].strip().capitalize()
    return cleaned or "Pastebin rejected the request."
