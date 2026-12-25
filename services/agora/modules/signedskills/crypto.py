"""Canonical serialisation, SHA-256, and what exactly is signed (Ed25519).

Every signature covers a domain prefix plus the canonical JSON of a statement that names the role (author, endorse,
agora), the skill, its name and version, the author, the signer and the content hash. A signature made for one role,
version or person can therefore never be read as another. The web rebuilds the same bytes itself before it signs
(web/src/lib/signedskills/canonical.ts), so keep both in step.
"""
from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

SIGNATURE_DOMAIN = b"agora-skill-signature/v2\n"
KEY_DOMAIN = b"agora-skill-key/v2\n"
REVOCATIONS_DOMAIN = b"agora-skill-revocations/v2\n"
_P = 2**255 - 19
# y coordinates of the curve's eight small-order points: such a "key" belongs to nobody, so it is not accepted.
_SMALL_ORDER_Y = frozenset({
    0, 1, _P - 1,
    0x05FC536D880238B13933C6D305ACDFD5F098EFF289F4C345B027B2C28F95E826,
    0x7A03AC9277FDC74EC6CC392CFA53202A0F67100D760B3CBA4FD84D3D706A17C7,
})


def canonical(content: Any) -> bytes:
    return json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def sha256_hex(content: dict[str, Any]) -> str:
    return hashlib.sha256(canonical(content)).hexdigest()


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


def key_id(public_key_b64: str) -> str:
    """Short stable name of a public key: the first 16 hex characters of the SHA-256 of its 32 raw bytes."""
    return hashlib.sha256(base64.b64decode(public_key_b64)).hexdigest()[:16]


def valid_public_key(b64_key: str) -> bool:
    try:
        raw = base64.b64decode(b64_key, validate=True)
        if len(raw) != 32 or b64(raw) != b64_key:
            return False
        y = int.from_bytes(raw, "little") & (2**255 - 1)
        if y >= _P or y in _SMALL_ORDER_Y:
            return False
        Ed25519PublicKey.from_public_bytes(raw)
        return True
    except Exception:  # noqa: BLE001 - anything unreadable is not a key
        return False


def verify_bytes(public_key_b64: str, signature_b64: str, message: bytes) -> bool:
    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key_b64, validate=True))
        key.verify(base64.b64decode(signature_b64, validate=True), message)
        return True
    except Exception:  # noqa: BLE001 - InvalidSignature or unreadable input: not verified
        return False


def signature_message(statement: dict[str, Any]) -> bytes:
    """The exact bytes signed for a statement about one skill version."""
    return SIGNATURE_DOMAIN + canonical(statement)


def statement(role: str, *, skill_id: str, name: str, version: int, author_id: str, signer_id: str, sha256: str) -> dict[str, Any]:
    return {"role": role, "skill_id": skill_id, "name": name, "version": version, "author_id": author_id,
            "signer_id": signer_id, "sha256": sha256}


def key_proof_message(user_id: str, public_key_b64: str) -> bytes:
    """What the holder of a new key signs with it, so nobody can register a key they do not hold."""
    return KEY_DOMAIN + canonical({"user_id": user_id, "public_key": public_key_b64})
