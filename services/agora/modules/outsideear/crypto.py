"""Encryption at rest for Outside Ear text (Fernet: AES-128-CBC + HMAC-SHA256), with key versions.

`AGORA_OUTSIDEEAR_KEY` holds one or more Fernet keys, separated by commas, newest first. The first key writes; every key
reads. Each stored text starts with the version (a short fingerprint) of the key that wrote it, so `needs_rotation` finds
the rows to re-encrypt (the `outsideear.rotate_keys` job does it). To rotate: put the new key first, wait for the job,
then remove the old key.

Production refuses to read or write without a valid key (503): there is no fallback there. In development and tests a key
is derived from an app secret.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException

UNREADABLE = "(This text can no longer be read.)"


class KeyMissing(HTTPException):
    def __init__(self) -> None:
        super().__init__(status_code=503, detail="Outside Ear is not set up on this server yet")


def _keys() -> list[bytes]:
    from agora.core.config import get_settings

    raw = [k.strip() for k in os.environ.get("AGORA_OUTSIDEEAR_KEY", "").split(",") if k.strip()]
    if not raw:
        s = get_settings()
        if s.is_production:
            raise KeyMissing()
        seed = ("outsideear:" + s.internal_webhook_secret).encode()
        raw = [base64.urlsafe_b64encode(hashlib.sha256(seed).digest()).decode()]
    keys = [k.encode() for k in raw]
    try:
        for k in keys:
            Fernet(k)
    except ValueError as exc:
        raise KeyMissing() from exc
    return keys


def require_key() -> None:
    """Raise 503 when this server may not store Outside Ear text (production without a valid key)."""
    _keys()


def _version(key: bytes) -> str:
    return "k" + hashlib.sha256(b"outsideear-key-version:" + key).hexdigest()[:8]


def enc(text: str) -> str:
    key = _keys()[0]
    return f"{_version(key)}:{Fernet(key).encrypt(text.encode()).decode()}"


def dec(token: str) -> str:
    """Decrypt; raises InvalidToken when no configured key wrote this text."""
    keys = _keys()
    version, sep, body = token.partition(":")
    if sep:
        keys = [k for k in keys if _version(k) == version]
    else:  # written before key versions
        body = token
    for k in keys:
        try:
            return Fernet(k).decrypt(body.encode()).decode()
        except InvalidToken:
            continue
    raise InvalidToken()


def dec_or_note(token: str | None) -> str:
    """For screens and exports: a lost or missing key shows a plain note, never an error page."""
    if not token:
        return ""
    try:
        return dec(token)
    except (InvalidToken, KeyMissing):
        return UNREADABLE


def needs_rotation(token: str | None) -> bool:
    return bool(token) and not str(token).startswith(_version(_keys()[0]) + ":")


def enc_json(obj: Any) -> str:
    return enc(json.dumps(obj))


def dec_json(token: str) -> Any:
    return json.loads(dec(token))


def person_tags(conversation_id: str, user_id: str) -> list[str]:
    """Keyed fingerprints of one person in one conversation, newest key first: enough to recognise them again, and to
    say "not this staff member", without storing who they are."""
    who = f"{conversation_id}|{user_id}".encode()
    return [hmac.new(k, b"outsideear-person:" + who, hashlib.sha256).hexdigest() for k in _keys()]


def pair_tags(a: str, b: str) -> list[str]:
    """Keyed fingerprints of an unordered pair of people, newest key first. Stored instead of the two ids."""
    pair = "|".join(sorted((a, b))).encode()
    return [hmac.new(k, b"outsideear-pair:" + pair, hashlib.sha256).hexdigest() for k in _keys()]
