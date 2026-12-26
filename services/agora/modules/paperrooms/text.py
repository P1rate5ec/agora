"""Text and links that come from papers, the model or members, made safe to post or show."""
from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlparse

_MARKUP = re.compile(r"[*`~\[\]<>|\\]")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def chat_line(text: str, limit: int = 1500) -> str:
    """One line of plain words for a group post: no markup, so a paper's title or a model's answer can never mention
    everyone, add a link or an image, or open a code block."""
    return " ".join(_MARKUP.sub("", text or "").split())[:limit]


def one_line(text: str, limit: int) -> str:
    return " ".join(_CONTROL.sub(" ", text or "").split())[:limit]


def safe_url(url: str | None) -> str:
    """The link if it is an ordinary public web address, else "". Agora never opens it: members click it."""
    raw = (url or "").strip()
    if not raw or len(raw) > 500 or re.search(r"[\s<>\"'\\\x00-\x1f\x7f]", raw):
        return ""
    try:
        u = urlparse(raw)
        host = (u.hostname or "").rstrip(".").lower()
        _ = u.port
    except ValueError:
        return ""
    if u.scheme.lower() not in ("http", "https") or u.username or u.password or "." not in host:
        return ""
    if host.endswith((".local", ".internal", ".localhost", ".lan")):
        return ""
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return "" if re.fullmatch(r"[\d.]+|0x[0-9a-f.x]+", host) else raw
    return ""
