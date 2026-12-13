from __future__ import annotations

import ipaddress
import re
from collections.abc import Iterable
from urllib.parse import urlparse

_TG_TOKEN_RE = re.compile(r"bot\d+:[A-Za-z0-9_-]{20,}")
_VK_TOKEN_PARAM_RE = re.compile(r"(access_token=)[^&\s'\"]+")
_BEARER_RE = re.compile(r"(Bearer\s+)[^\s'\"]+", re.IGNORECASE)


def sanitize_secrets(text: str, extra_secrets: Iterable[str] = ()) -> str:
    """Redact known token patterns and explicit secret strings from text/logs."""
    if not text:
        return text
    cleaned = _TG_TOKEN_RE.sub("bot[REDACTED]", text)
    cleaned = _VK_TOKEN_PARAM_RE.sub(r"\1[REDACTED]", cleaned)
    cleaned = _BEARER_RE.sub(r"\1[REDACTED]", cleaned)
    for secret in extra_secrets:
        s = (secret or "").strip()
        if len(s) >= 6 and s in cleaned:
            cleaned = cleaned.replace(s, "[REDACTED]")
    return cleaned


def validate_public_http_url(url: str) -> bool:
    """Return True only for public http/https URLs (blocks localhost & private/link-local IPs)."""
    try:
        parsed = urlparse((url or "").strip())
    except ValueError:
        return False

    if parsed.scheme not in {"http", "https"}:
        return False

    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False

    if host == "localhost" or host.endswith((".local", ".localhost", ".internal")):
        return False

    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        # Domain name (not a literal IP)
        return True

    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )
