"""The limits, context kinds and input checks of a thank-you."""
from __future__ import annotations

import ipaddress
import re
import unicodedata
from urllib.parse import urlsplit

from agora.core.errors import BadRequest

MIN_TEXT = 40
MAX_TEXT = 1500
PER_DAY = 5
PAIR_COOLDOWN_DAYS = 7
RECIPROCAL_WINDOW_DAYS = 30
MAX_EDITS = 5
WEIGHT_RECIPROCAL = 0.25
WEIGHT_SAME_GROUP = 0.5
# Values only ever get added: stored rows and other modules keep using the older ones.
CONTEXT_KINDS = ("paper", "project", "missingpiece", "secondopinion", "other",
                 "favorloops", "coldread", "overmyshoulder", "outside_ear", "grantshelf", "proam_request")
# Kinds whose giver is named to the receiver only: on a profile they read "a member" and "other".
PRIVATE_KINDS = frozenset({"outside_ear"})

_BIDI = frozenset("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")
_DOI = re.compile(r"10\.\d+(?:\.\d+)*/\S+")


def clean_text(text: str | None) -> str:
    """Trimmed text within the length limits, free of characters that could make it display as something else."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if any(ch in _BIDI or (unicodedata.category(ch) in ("Cc", "Cs") and ch not in "\n\t") for ch in text):
        raise BadRequest("text has hidden control characters; please retype it")
    if len(text) < MIN_TEXT:
        raise BadRequest(f"say what the help was and what it unblocked (at least {MIN_TEXT} characters)")
    if len(text) > MAX_TEXT:
        raise BadRequest(f"too long (at most {MAX_TEXT} characters)")
    from agora.modules.moderation import api as mod

    ok, reasons = mod.check_text(text)
    if not ok:
        from agora.modules.moderation.api import plain_reasons

        raise BadRequest("text not allowed: " + plain_reasons(reasons))
    return text


def clean_link(link: str | None) -> str | None:
    """A web address (public host name, no sign-in part) or a DOI; None when empty."""
    link = (link or "").strip()
    if not link:
        return None
    bad = BadRequest("link must be a web address (https://...) or a DOI (10.xxxx/...)")
    if any(ch.isspace() or not ch.isprintable() or ch in "<>\"'`\\" for ch in link):
        raise bad
    if _DOI.fullmatch(link[4:] if link.lower().startswith("doi:") else link):
        return link
    try:
        parts = urlsplit(link)
        host = (parts.hostname or "").rstrip(".")
        _ = parts.port  # raises on a bad port
    except ValueError as exc:
        raise bad from exc
    if parts.scheme not in ("http", "https") or "@" in parts.netloc or not parts.netloc.isascii():
        raise bad
    if "." not in host or host.endswith(".localhost"):
        raise bad
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if host.rsplit(".", 1)[-1].isdigit():  # short forms such as 127.1
            raise bad from None
        return link
    raise bad


def clean_kind(kind: str | None) -> str | None:
    if kind is not None and kind not in CONTEXT_KINDS:
        raise BadRequest("unknown context_kind")
    return kind
