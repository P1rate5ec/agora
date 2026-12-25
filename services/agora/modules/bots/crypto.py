"""Encryption of bot secrets at rest: `agora.core.crypto.seal_secret` (key from AGORA_SECRETS_KEY).

Values written before that (no "enc:v1:" prefix) were sealed under a key derived from AGORA_INTERNAL_WEBHOOK_SECRET;
they stay readable and move to the current form the next time they are written (a secret rotation).
"""
from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from agora.core.config import get_settings
from agora.core.crypto import is_sealed, open_secret, seal_secret


class Unreadable(Exception):
    """The stored value cannot be decrypted with the current keys."""


def _legacy() -> Fernet:
    digest = hashlib.sha256(("agora-bots:" + get_settings().internal_webhook_secret).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt(value: str) -> str:
    return seal_secret(value)


def decrypt(token: str) -> str:
    try:
        if is_sealed(token):
            return open_secret(token) or ""
        return _legacy().decrypt(token.encode()).decode()
    except (InvalidToken, ValueError) as exc:
        raise Unreadable from exc
