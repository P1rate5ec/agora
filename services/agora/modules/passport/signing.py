"""Signing of passports: Ed25519 (public keys published, anyone can check) or HMAC-SHA256 (checkable only through Agora).

Environment:
- `AGORA_PASSPORT_ED25519_SEED`: base64 of a 32-byte seed. The signing key.
- `AGORA_PASSPORT_PREVIOUS_KEYS`: comma-separated base64 PUBLIC keys that signed before the last rotation. They only
  check, never sign. Keep one for at least the lifetime of a passport (24 h); drop it at once if its seed leaked.
- `AGORA_PASSPORT_HMAC_KEY`: a secret of at least 32 characters, used only when no seed is set.

With no key, development and tests use a throw-away key and mark the signature `ephemeral: true`. Production refuses
(503): a passport signed with a key that is gone after the next restart could never be checked.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import logging
import os
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from fastapi import HTTPException

log = logging.getLogger("agora.passport")

SEED_ENV = "AGORA_PASSPORT_ED25519_SEED"
PREVIOUS_ENV = "AGORA_PASSPORT_PREVIOUS_KEYS"
HMAC_ENV = "AGORA_PASSPORT_HMAC_KEY"
MIN_HMAC_CHARS = 32

_ephemeral: Ed25519PrivateKey | None = None


class SigningUnavailable(HTTPException):
    def __init__(self) -> None:
        super().__init__(status_code=503, detail="passports cannot be issued or checked right now: signing is not set up on this server")


def canonical(doc: dict[str, Any]) -> bytes:
    """The signed bytes: JSON with sorted keys, no spaces, UTF-8, the `signature` member left out. Raises ValueError
    or TypeError for anything that has no single JSON form (NaN, dates, ...)."""
    body = {k: v for k, v in doc.items() if k != "signature"}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def _production() -> bool:
    from agora.core.config import get_settings

    return get_settings().env == "production"


def _bad_config(what: str) -> SigningUnavailable:
    log.error("passport signing is misconfigured: %s", what)  # names the setting, never its value
    return SigningUnavailable()


def _ed_key() -> tuple[Ed25519PrivateKey, bool] | None:
    """(signing key, ephemeral?), or None in HMAC mode."""
    global _ephemeral
    seed = os.environ.get(SEED_ENV, "").strip()
    if seed:
        try:
            return Ed25519PrivateKey.from_private_bytes(base64.b64decode(seed, validate=True)), False
        except ValueError:  # binascii.Error included
            raise _bad_config(f"{SEED_ENV} is not base64 of 32 bytes") from None
    if os.environ.get(HMAC_ENV):
        return None
    if _production():
        raise _bad_config(f"{SEED_ENV} is not set")
    if _ephemeral is None:
        _ephemeral = Ed25519PrivateKey.generate()
    return _ephemeral, True


def _hmac_key() -> bytes:
    key = os.environ.get(HMAC_ENV, "")
    if len(key) < MIN_HMAC_CHARS:
        raise _bad_config(f"{HMAC_ENV} is shorter than {MIN_HMAC_CHARS} characters")
    return key.encode()


def _pub_b64(k: Ed25519PrivateKey) -> str:
    return base64.b64encode(k.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()


def key_id_of(public_key_b64: str) -> str:
    return hashlib.sha256(public_key_b64.encode()).hexdigest()[:16]


def _previous() -> dict[str, str]:
    """{key id: public key} of the retired keys. A malformed entry is logged and skipped: it can only fail to verify."""
    out: dict[str, str] = {}
    for raw in os.environ.get(PREVIOUS_ENV, "").split(","):
        if not raw.strip():
            continue
        try:
            data = base64.b64decode(raw.strip(), validate=True)
            Ed25519PublicKey.from_public_bytes(data)
        except ValueError:
            log.error("%s has an entry that is not a base64 Ed25519 public key", PREVIOUS_ENV)
            continue
        pub = base64.b64encode(data).decode()
        out[key_id_of(pub)] = pub
    return out


def public_key_info() -> dict[str, Any]:
    """The current key, and under `keys` every key a passport in circulation may have been signed with."""
    k = _ed_key()
    if k is None:
        _hmac_key()
        return {"alg": "HS256", "public_key": None, "keys": [], "note": "HMAC: verify with POST /v1/passport/verify"}
    pub = _pub_b64(k[0])
    current = {"alg": "Ed25519", "public_key": pub, "key_id": key_id_of(pub)}
    older = [{"alg": "Ed25519", "public_key": p, "key_id": i, "status": "retired"} for i, p in _previous().items() if p != pub]
    return {**current, "ephemeral": k[1], "keys": [{**current, "status": "current"}, *older]}


def sign(doc: dict[str, Any]) -> dict[str, Any]:
    msg = canonical(doc)
    k = _ed_key()
    if k is None:
        mac = hmac.new(_hmac_key(), msg, hashlib.sha256).digest()
        return {"alg": "HS256", "value": base64.urlsafe_b64encode(mac).decode()}
    return {"alg": "Ed25519", "key_id": key_id_of(_pub_b64(k[0])), "value": base64.urlsafe_b64encode(k[0].sign(msg)).decode(),
            "ephemeral": k[1]}


def check(doc: dict[str, Any]) -> str:
    """"ok" | "bad_signature" | "unknown_key" | "malformed". Only the signature: dates and withdrawal are service.verify."""
    sig = doc.get("signature")
    if not isinstance(sig, dict) or not isinstance(sig.get("value"), str):
        return "malformed"
    try:
        msg = canonical(doc)
        raw = base64.b64decode(sig["value"], altchars=b"-_", validate=True)
    except (TypeError, ValueError, RecursionError, binascii.Error):
        return "malformed"
    k = _ed_key()
    if sig.get("alg") == "HS256":
        if k is not None:
            return "unknown_key"
        return "ok" if hmac.compare_digest(hmac.new(_hmac_key(), msg, hashlib.sha256).digest(), raw) else "bad_signature"
    if sig.get("alg") != "Ed25519":
        return "malformed"
    keys = _previous()
    if k is not None:
        pub = _pub_b64(k[0])
        keys[key_id_of(pub)] = pub
    pub = keys.get(str(sig.get("key_id")))
    if pub is None:
        return "unknown_key"
    try:
        Ed25519PublicKey.from_public_bytes(base64.b64decode(pub)).verify(raw, msg)
        return "ok"
    except InvalidSignature:
        return "bad_signature"


def is_test_key(signature: dict[str, Any]) -> bool:
    """Was a checked signature made with this server's throw-away key? Asked of the key itself: the `ephemeral` mark in
    a passport is outside the signed bytes, so anyone could change it."""
    k = _ed_key()
    return k is not None and k[1] and signature.get("alg") == "Ed25519" and signature.get("key_id") == key_id_of(_pub_b64(k[0]))


def verify(doc: dict[str, Any]) -> bool:
    return check(doc) == "ok"
