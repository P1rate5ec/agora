"""Agora's own signing key for skills: one current key, plus the public halves of earlier ones.

- `AGORA_SKILL_SIGNING_KEY`: base64 of the 32-byte seed of the current key. Production refuses to sign without it.
  Elsewhere a fixed development key is derived from the webhook secret, so restarts and several workers agree.
- `AGORA_SKILL_PUBLIC_KEYS`: comma-separated base64 public keys of earlier signing keys that are still trusted. To rotate:
  put the old public key here, then set the new seed. Installed skills keep working. To distrust an old key, leave it
  out; its skills then pause, visibly, until their authors run the tests again (which countersigns them anew).
"""
from __future__ import annotations

import base64
import hashlib
import logging
import os
import re
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.config import get_settings

from . import crypto
from .models import SSSignature

log = logging.getLogger("agora.signedskills")
ENV_SEED = "AGORA_SKILL_SIGNING_KEY"
ENV_PUBLIC = "AGORA_SKILL_PUBLIC_KEYS"
MISSING = "Agora's signing key for skills is not set up on this server, so nothing can be published yet. Nothing is lost."


class SigningKeyMissing(HTTPException):
    def __init__(self) -> None:
        super().__init__(status_code=503, detail={"code": "signing_key_missing", "message": MISSING})


def _private() -> Ed25519PrivateKey | None:
    seed = os.environ.get(ENV_SEED, "").strip()
    if seed:
        try:
            return Ed25519PrivateKey.from_private_bytes(base64.b64decode(seed, validate=True))
        except ValueError:
            log.error("%s is not the base64 of a 32-byte seed", ENV_SEED)
            return None
    s = get_settings()
    if s.is_production:
        log.error("%s is not set: skills cannot be published", ENV_SEED)
        return None
    return Ed25519PrivateKey.from_private_bytes(
        hashlib.sha256(b"agora-skill-signing-dev:" + s.internal_webhook_secret.encode()).digest())


def _public(k: Ed25519PrivateKey) -> str:
    return crypto.b64(k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw))


def ready() -> bool:
    return _private() is not None


def current_public_key() -> str | None:
    k = _private()
    return _public(k) if k else None


def trusted_keys() -> dict[str, str]:
    """{key id: public key} of every Agora key whose countersignatures count."""
    out: dict[str, str] = {}
    cur = current_public_key()
    for pub in [*([cur] if cur else []), *re.split(r"[\s,]+", os.environ.get(ENV_PUBLIC, "").strip())]:
        if not pub:
            continue
        if crypto.valid_public_key(pub):
            out[crypto.key_id(pub)] = pub
        else:
            log.error("%s holds a value that is not a public key", ENV_PUBLIC)
    return out


def sign(message: bytes) -> tuple[str, str, str]:
    """(signature, public key, key id) with the current key; raises SigningKeyMissing when there is none."""
    k = _private()
    if k is None:
        raise SigningKeyMissing()
    pub = _public(k)
    return crypto.b64(k.sign(message)), pub, crypto.key_id(pub)


def info() -> dict[str, Any]:
    pub = current_public_key()
    return {"public_key": pub, "key_id": crypto.key_id(pub) if pub else None, "ready": pub is not None,
            "trusted": [{"key_id": i, "public_key": p, "current": p == pub} for i, p in trusted_keys().items()]}


def health(db: Session) -> dict[str, Any]:
    """For staff and the hourly job: can we sign, and is every key that signed a skill still trusted?"""
    known = set(trusted_keys())
    used = set(db.execute(select(SSSignature.key_id).where(SSSignature.kind == "agora").distinct()).scalars())
    return {"can_sign": ready(), "key_ids": sorted(known), "untrusted_key_ids_in_use": sorted(used - known)}


def check_health(db: Session) -> dict[str, Any]:
    """Periodic: a rotation that forgot the old public key is reported, not noticed by members first."""
    h = health(db)
    if not h["can_sign"]:
        log.error("skills: no usable signing key (%s)", ENV_SEED)
    if h["untrusted_key_ids_in_use"]:
        log.error("skills: published skills were signed with Agora keys missing from %s: %s", ENV_PUBLIC,
                  ", ".join(h["untrusted_key_ids_in_use"]))
    return h
