"""Server-side envelope encryption for sealed payloads. This mode is NOT end-to-end encrypted:
the server holds the key that unwraps every per-seal key. Use the hash-only mode (or the vault's
client-side encryption) when the server must never see content.

- Per-seal data key: 32 random bytes; payload = AES-256-GCM(data_key, nonce12, aad=b"agora-seal/v1|"+seal_id).
- Data key wrapped with AES-256-GCM(server_key, nonce12, aad=b"agora-seal-key/v1|"+seal_id).
- Server key: env AGORA_SEAL_SERVER_KEY = base64 of 32 bytes. When unset (dev/tests only) a key is derived
  from AGORA_INTERNAL_WEBHOOK_SECRET with HKDF and key_version is "dev-derived". Production seals nothing without
  the key; payloads a server sealed with a derived key before it had one stay readable.
"""
from __future__ import annotations

import base64
import os

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

DERIVED = "dev-derived"


class SealKeyMissing(RuntimeError):
    """Production has no AGORA_SEAL_SERVER_KEY: nothing can be sealed on the server."""


def server_key() -> tuple[bytes, str]:
    raw = os.environ.get("AGORA_SEAL_SERVER_KEY", "").strip()
    if raw:
        key = base64.b64decode(raw)
        if len(key) != 32:
            raise ValueError("AGORA_SEAL_SERVER_KEY must be base64 of 32 bytes")
        return key, os.environ.get("AGORA_SEAL_SERVER_KEY_VERSION", "v1")
    from agora.core.config import get_settings

    if get_settings().is_production:
        raise SealKeyMissing("AGORA_SEAL_SERVER_KEY is not set")
    return _derived_key(), DERIVED


def _derived_key() -> bytes:
    from agora.core.config import get_settings

    secret = get_settings().internal_webhook_secret.encode()
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b"agora-seal-dev", info=b"server-key").derive(secret)


def encrypt(seal_id: str, payload: bytes) -> dict[str, bytes | str]:
    data_key = AESGCM.generate_key(bit_length=256)
    nonce, key_nonce = os.urandom(12), os.urandom(12)
    ct = AESGCM(data_key).encrypt(nonce, payload, b"agora-seal/v1|" + seal_id.encode())
    skey, version = server_key()
    wrapped = AESGCM(skey).encrypt(key_nonce, data_key, b"agora-seal-key/v1|" + seal_id.encode())
    return {"ciphertext": ct, "nonce": nonce, "wrapped_key": wrapped, "key_nonce": key_nonce, "key_version": version}


def decrypt(seal_id: str, ciphertext: bytes, nonce: bytes, wrapped_key: bytes, key_nonce: bytes,
            key_version: str | None = None) -> bytes:
    """`key_version` is the one stored with the payload: it says which key opens it."""
    skey = _derived_key() if key_version == DERIVED else server_key()[0]
    data_key = AESGCM(skey).decrypt(key_nonce, wrapped_key, b"agora-seal-key/v1|" + seal_id.encode())
    return AESGCM(data_key).decrypt(nonce, ciphertext, b"agora-seal/v1|" + seal_id.encode())
