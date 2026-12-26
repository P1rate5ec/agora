"""Shape checks for what clients send (agora-vault/v1). The server cannot tell good ciphertext from bad, but it can
refuse anything that is not one of the opaque pieces of the protocol: an extra field in an envelope or in
`encrypted_meta` would be readable text stored by mistake, and an unbounded one would be free storage."""
from __future__ import annotations

import base64
import binascii
import re
from typing import Any

from .protocol import ALG

HEX64 = re.compile(r"^[0-9a-f]{64}$")
ENVELOPE_KEYS = {"v", "alg", "epk", "nonce", "ct"}
META_KEYS = {"nonce", "ct"}
MAX_NONCE_B64 = 32
MAX_WRAPPED_B64 = 1024  # a wrapped entry key is 64 characters; a wrapped recovery share a few hundred
MAX_META_B64 = 16_384  # salt, title, file name and type
OVERHEAD = 24_576  # JSON around a ciphertext: envelope, encrypted_meta, field names


def check_b64(s: Any, field: str, limit: int | None = None) -> bytes:
    if not isinstance(s, str) or (limit is not None and len(s) > limit):
        raise ValueError(f"{field} must be base64" if limit is None or not isinstance(s, str) else f"{field} is too long")
    try:
        return base64.b64decode(s, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError(f"{field} must be base64") from exc


def check_envelope(env: Any) -> None:
    if (not isinstance(env, dict) or env.get("v") != 1 or env.get("alg", ALG) != ALG or set(env) - ENVELOPE_KEYS
            or not all(isinstance(env.get(k), str) for k in ("epk", "nonce", "ct"))):
        raise ValueError("wrapped key must be an agora-vault/v1 envelope {v, alg, epk, nonce, ct}")
    if len(check_b64(env["epk"], "epk", 64)) != 32:
        raise ValueError("epk must be 32 bytes")
    check_b64(env["nonce"], "nonce", MAX_NONCE_B64)
    check_b64(env["ct"], "ct", MAX_WRAPPED_B64)


def check_meta(meta: Any, required: bool) -> None:
    if meta is None and not required:
        return
    if not isinstance(meta, dict) or set(meta) != META_KEYS or not meta["ct"]:
        raise ValueError("a salted commitment needs encrypted_meta {nonce, ct} (the salt is kept inside it)")
    check_b64(meta["nonce"], "encrypted_meta nonce", MAX_NONCE_B64)
    check_b64(meta["ct"], "encrypted_meta", MAX_META_B64)


def check_commitment(value: str) -> str:
    value = value.lower()
    if not HEX64.match(value):
        raise ValueError("sha256 must be 64 hex characters")
    return value


def max_content_bytes(method: str, path: str, blob_limit: int) -> int:
    """The largest plaintext a client can store through `path`: the request size limit the server really applies
    there (core/http.py), minus the JSON around the ciphertext, base64 and the 16-byte tag."""
    from agora.core.config import get_settings
    from agora.core.http import UPLOAD_PATH_PATTERNS

    s = get_settings()
    body = s.max_body_bytes
    if body > 0 and method in ("POST", "PUT") and any(p.match(path) for p in UPLOAD_PATH_PATTERNS):
        body = max(body, s.upload_max_body_bytes)
    room = blob_limit if body <= 0 else min(blob_limit, body - OVERHEAD)
    return max(0, room // 4 * 3 - 16)
