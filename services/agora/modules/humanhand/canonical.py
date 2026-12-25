"""The exact text a sealed record is made of, its commitments and Agora's signature. Names, notes and links are not
in the text itself: the text holds a salted fingerprint of each, and the value travels beside it. A renamed or
deleted account therefore never changes the sealed text, and erasing a person removes their words for good."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from agora.core.config import get_settings

from .verify import BODY_FORMAT, EXPORT_FORMAT  # noqa: F401 - one definition, used for sealing and for checking

SIGN_PREFIX = "agora-human-hand/v1|"


def dumps(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def salted(value: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """(value with a fresh random salt, its commitment)."""
    opening = {"salt": secrets.token_hex(16), **value}
    return opening, sha256(dumps(opening))


def _key() -> Ed25519PrivateKey:
    """AGORA_HUMANHAND_SIGNING_KEY (base64 of 32 bytes) if set, else derived from the server's own secret, so the
    key is the same after a restart and on every worker."""
    seed = os.environ.get("AGORA_HUMANHAND_SIGNING_KEY", "")
    if seed:
        return Ed25519PrivateKey.from_private_bytes(base64.b64decode(seed))
    s = get_settings()
    base = s.secrets_key or s.internal_webhook_secret
    return Ed25519PrivateKey.from_private_bytes(hashlib.sha256(b"agora.humanhand.sign:" + base.encode()).digest())


def public_key_b64() -> str:
    raw = _key().public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(raw).decode()


def sign(content_sha256: str) -> str:
    return base64.b64encode(_key().sign((SIGN_PREFIX + content_sha256).encode())).decode()


def signature_ok(content_sha256: str, signature: str, public_key: str) -> bool:
    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key, validate=True))
        key.verify(base64.b64decode(signature, validate=True), (SIGN_PREFIX + content_sha256).encode())
        return True
    except (InvalidSignature, ValueError):
        return False
