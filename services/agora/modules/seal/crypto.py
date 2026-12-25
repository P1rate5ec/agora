"""Server-side envelope encryption for sealed payloads. This mode is NOT end-to-end encrypted:
the server holds the key that unwraps every per-seal key. Use the hash-only mode (or the vault's
client-side encryption) when the server must never see content.

- Per-seal data key: 32 random bytes; payload = AES-256-GCM(data_key, nonce12, aad=b"agora-seal/v1|"+seal_id).
- Data key wrapped with AES-256-GCM(server_key, nonce12, aad=b"agora-seal-key/v1|"+seal_id).
- Server key: env AGORA_SEAL_SERVER_KEY = base64 of 32 bytes, label AGORA_SEAL_SERVER_KEY_VERSION (default "v1").
- Rotation: put the new key in AGORA_SEAL_SERVER_KEY with a new version label and keep the old one readable in
  AGORA_SEAL_SERVER_KEYS_OLD ("v1=<base64>,v0=<base64>"). `rewrap` moves a row to the current key.
- When unset (dev/tests only) a key is derived from AGORA_INTERNAL_WEBHOOK_SECRET with HKDF and key_version is
  "dev-derived"; production refuses to store new content under it.
"""
from __future__ import annotations

import base64
import binascii
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

DEV_VERSION = "dev-derived"


class KeyUnavailable(RuntimeError):
    """The server key a payload was stored under is not configured (or none is configured in production)."""


def _parse(raw: str, name: str) -> bytes:
    try:
        key = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        key = b""
    if len(key) != 32:
        raise ValueError(f"{name} must be base64 of 32 bytes")
    return key


def _dev_key() -> bytes:
    from agora.core.config import get_settings

    secret = get_settings().internal_webhook_secret.encode()
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b"agora-seal-dev", info=b"server-key").derive(secret)


def server_key() -> tuple[bytes, str]:
    """The current key and its version label."""
    raw = os.environ.get("AGORA_SEAL_SERVER_KEY", "").strip()
    if raw:
        return _parse(raw, "AGORA_SEAL_SERVER_KEY"), os.environ.get("AGORA_SEAL_SERVER_KEY_VERSION", "v1").strip() or "v1"
    return _dev_key(), DEV_VERSION


def old_keys() -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    for part in os.environ.get("AGORA_SEAL_SERVER_KEYS_OLD", "").split(","):
        label, _, raw = part.strip().partition("=")
        if label and raw:
            out[label.strip()] = _parse(raw.strip(), "AGORA_SEAL_SERVER_KEYS_OLD")
    return out


def key_for(version: str | None) -> bytes:
    """The key a row was wrapped with. Rows without a label are read with the current key."""
    current, label = server_key()
    if version in (None, "", label):
        return current
    old = old_keys()
    if version in old:
        return old[version]
    if version == DEV_VERSION:
        return _dev_key()
    raise KeyUnavailable("the key this content was stored with is not configured")


def require_storage_key() -> None:
    from agora.core.config import get_settings

    if server_key()[1] == DEV_VERSION and get_settings().is_production:
        raise KeyUnavailable("sealed storage needs AGORA_SEAL_SERVER_KEY")


def encrypt(seal_id: str, payload: bytes) -> dict[str, bytes | str]:
    require_storage_key()
    data_key = AESGCM.generate_key(bit_length=256)
    nonce, key_nonce = os.urandom(12), os.urandom(12)
    ct = AESGCM(data_key).encrypt(nonce, payload, b"agora-seal/v1|" + seal_id.encode())
    skey, version = server_key()
    wrapped = AESGCM(skey).encrypt(key_nonce, data_key, b"agora-seal-key/v1|" + seal_id.encode())
    return {"ciphertext": ct, "nonce": nonce, "wrapped_key": wrapped, "key_nonce": key_nonce, "key_version": version}


def _unwrap(seal_id: str, wrapped_key: bytes, key_nonce: bytes, version: str | None) -> bytes:
    try:
        return AESGCM(key_for(version)).decrypt(key_nonce, wrapped_key, b"agora-seal-key/v1|" + seal_id.encode())
    except InvalidTag as exc:
        raise KeyUnavailable("the stored key does not open this content") from exc


def decrypt(seal_id: str, ciphertext: bytes, nonce: bytes, wrapped_key: bytes, key_nonce: bytes,
            key_version: str | None = None) -> bytes:
    data_key = _unwrap(seal_id, wrapped_key, key_nonce, key_version)
    try:
        return AESGCM(data_key).decrypt(nonce, ciphertext, b"agora-seal/v1|" + seal_id.encode())
    except InvalidTag as exc:
        raise KeyUnavailable("the stored content was changed or damaged") from exc


def rewrap(seal_id: str, wrapped_key: bytes, key_nonce: bytes, version: str | None) -> tuple[bytes, bytes, str]:
    """(wrapped key, nonce, version) under the current server key; the content itself is untouched."""
    data_key = _unwrap(seal_id, wrapped_key, key_nonce, version)
    skey, label = server_key()
    new_nonce = os.urandom(12)
    return AESGCM(skey).encrypt(new_nonce, data_key, b"agora-seal-key/v1|" + seal_id.encode()), new_nonce, label


def wrap_text(seal_id: str, text: str) -> str:
    """A short owner-only secret (the blinding code) encrypted under the current server key: "version:base64"."""
    require_storage_key()
    skey, version = server_key()
    nonce = os.urandom(12)
    ct = AESGCM(skey).encrypt(nonce, text.encode(), b"agora-seal-salt/v1|" + seal_id.encode())
    return f"{version}:{base64.b64encode(nonce + ct).decode()}"


def unwrap_text(seal_id: str, stored: str) -> str:
    version, _, raw = stored.partition(":")
    blob = base64.b64decode(raw)
    try:
        return AESGCM(key_for(version)).decrypt(blob[:12], blob[12:], b"agora-seal-salt/v1|" + seal_id.encode()).decode()
    except InvalidTag as exc:
        raise KeyUnavailable("the stored secret code cannot be opened") from exc
