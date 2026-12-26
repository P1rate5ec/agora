"""Agora's signature on a chain entry, so one downloaded proof file can be checked offline.

A hash chain entry recomputes for anyone who invents one; the Ed25519 signature is what ties it to Agora. The key is
derived from the seal server key (HKDF, its own label), so there is nothing extra to configure; the public keys, also of
rotated server keys, are published at GET /v1/seal/keys. Signed bytes: "agora-seal-signature/v1|" + entry_hash.
"""
from __future__ import annotations

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from . import crypto

DOMAIN = "agora-seal-signature/v1"


def _private(server_key: bytes) -> Ed25519PrivateKey:
    seed = HKDF(algorithm=hashes.SHA256(), length=32, salt=b"agora-seal-signing", info=b"ed25519/v1").derive(server_key)
    return Ed25519PrivateKey.from_private_bytes(seed)


def _public_hex(key: Ed25519PrivateKey) -> str:
    return key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()


def sign_entry(entry_hash: str) -> dict:
    raw, version = crypto.server_key()
    key = _private(raw)
    return {"algorithm": "ed25519", "domain": DOMAIN, "public_key": _public_hex(key), "key_version": version,
            "test_key": version == crypto.DEV_VERSION,
            "signature": key.sign(f"{DOMAIN}|{entry_hash}".encode()).hex()}


def public_keys() -> list[dict]:
    raw, version = crypto.server_key()
    out = [{"key_version": version, "public_key": _public_hex(_private(raw)), "current": True,
            "test_key": version == crypto.DEV_VERSION}]
    out += [{"key_version": v, "public_key": _public_hex(_private(k)), "current": False, "test_key": False}
            for v, k in crypto.old_keys().items() if v != version]
    return out
