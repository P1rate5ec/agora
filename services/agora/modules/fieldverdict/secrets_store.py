"""Encryption at rest of questions and answers (AES-256-GCM, bound to the row id)."""
from __future__ import annotations

import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from fastapi import HTTPException

from agora.core.config import get_settings


def _key() -> bytes:
    raw = os.environ.get("AGORA_FIELDVERDICT_MASTER_KEY", "").encode()
    if not raw:
        if get_settings().is_production:  # fail closed: never under a key derived from another secret
            raise HTTPException(status_code=503, detail="Field Verdict storage is not set up on this server yet")
        raw = ("dev-fieldverdict|" + get_settings().internal_webhook_secret).encode()
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b"agora-fieldverdict", info=b"v1").derive(raw)


def enc(text: str, aad: str) -> tuple[bytes, bytes]:
    nonce = os.urandom(12)
    return nonce, AESGCM(_key()).encrypt(nonce, text.encode(), aad.encode())


def dec(nonce: bytes, ct: bytes, aad: str) -> str:
    """The text, or "" when it was erased or does not authenticate."""
    if not ct:
        return ""
    try:
        return AESGCM(_key()).decrypt(nonce, ct, aad.encode()).decode()
    except InvalidTag:
        return ""
