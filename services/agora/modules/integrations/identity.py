"""Self-service identity claim: a member pastes an ORCID iD or picks an OpenAlex author page, with NO ORCID sign-in.

Works come from OpenAlex only (never ORCID's API on this path). Nobody proved the member owns the identity, so the
connection and every work are stored and shown as unverified; a later verified ORCID sign-in upgrades them
(`service.connect` clears the flag when the account equals the signed-in iD). One unverified identity per member.
All OpenAlex text (names, institutions, titles) is untrusted: it is returned as data only, never put in an LLM
system prompt, and the UI renders it as escaped text.
"""
from __future__ import annotations

import re
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.ratelimit import AnonRateLimiter

from . import service, settings
from .clients_more import get_client
from .models import IntegrationConnection

CLAIM_SOURCE = "openalex"
_ORCID = re.compile(r"^(?:https?://orcid\.org/)?(\d{4})-?(\d{4})-?(\d{4})-?(\d{3}[\dXx])$")
_AUTHOR = re.compile(r"^(?:https?://openalex\.org/)?(A\d{3,15})$")
_limiter = AnonRateLimiter(per_minute=12)  # shared by search and claim; per member


def check_rate(user_id: str, kind: str) -> None:
    if not _limiter.allow(f"{kind}:{user_id}"):
        raise service.IntegrationError(429, "too many lookups; wait a minute and try again")


def orcid_checksum_ok(digits15: str, check: str) -> bool:
    """ISO 7064 mod 11-2 (the ORCID check digit)."""
    total = 0
    for ch in digits15:
        total = (total + int(ch)) * 2
    result = (12 - total % 11) % 11
    return ("X" if result == 10 else str(result)) == check.upper()


def normalise_orcid(raw: str) -> str | None:
    m = _ORCID.match((raw or "").strip())
    if not m:
        return None
    digits = "".join(m.groups())
    if not orcid_checksum_ok(digits[:15], digits[15]):
        return None
    d = digits.upper()
    return f"{d[:4]}-{d[4:8]}-{d[8:12]}-{d[12:]}"


def normalise_identity(raw: str) -> str:
    """ORCID iD (checksum validated) or OpenAlex author id -> the canonical account id; 422 otherwise."""
    value = (raw or "").strip()
    orcid = normalise_orcid(value)
    if orcid:
        return orcid
    m = _AUTHOR.match(value)
    if m:
        return m.group(1)
    raise service.IntegrationError(422, "enter a valid ORCID iD (0000-0000-0000-0000) or pick an author page")


def clean_query(q: str) -> str:
    q = re.sub(r"\s+", " ", (q or "")).strip()
    if len(q) < 2 or len(q) > 100 or any(ord(c) < 32 for c in q):
        raise service.IntegrationError(422, "type 2 to 100 characters of your name")
    return q


def search_authors(user_id: str, q: str) -> list[dict[str, Any]]:
    check_rate(user_id, "search")
    query = clean_query(q)
    try:
        client = get_client("openalex")
        assert client is not None
        return client.search_authors(query)
    except settings.IntegrationsConfigError as exc:
        raise service.IntegrationError(503, "research imports are not configured") from exc
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise service.IntegrationError(502, "OpenAlex did not respond usefully") from exc


def unverified_connections(db: Session, user_id: str) -> list[IntegrationConnection]:
    return list(db.execute(select(IntegrationConnection).where(
        IntegrationConnection.user_id == user_id, IntegrationConnection.unverified.is_(True))).scalars())


def current_claim(db: Session, user_id: str) -> IntegrationConnection | None:
    rows = unverified_connections(db, user_id)
    return rows[0] if rows else None


def claim(db: Session, user_id: str, identity: str, display_name: str = "") -> dict[str, Any]:
    """Connect OpenAlex to the claimed identity (the request is the member's explicit consent) and import its works."""
    check_rate(user_id, "claim")
    account = normalise_identity(identity)
    conn = service.connect(db, user_id, CLAIM_SOURCE, True, account)  # 409 if a different unverified claim exists
    conn.display_name = re.sub(r"[\x00-\x1f]", " ", display_name or "").strip()[:200] if conn.unverified else ""
    count = service.sync(db, user_id, CLAIM_SOURCE)
    return {"claim": service.conn_dict(conn) | {"verified": service.is_verified(db, conn)}, "imported": count}


def remove_claim(db: Session, user_id: str) -> int:
    """Disconnect the unverified identity and delete everything imported from it."""
    deleted = 0
    for c in unverified_connections(db, user_id):
        deleted += service.disconnect(db, user_id, c.source)
    return deleted
