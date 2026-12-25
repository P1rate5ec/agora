"""Functions other modules may call."""
from __future__ import annotations

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from agora.core.errors import Conflict

from . import keys, recovery, sealing, service, wire
from .models import VaultAccess, VaultEntry, VaultKey, VaultShare


def public_key(db: Session, user_id: str) -> str | None:
    k = service.get_key(db, user_id)
    return k.public_key if k else None


def key_fingerprint(db: Session, user_id: str) -> str | None:
    """Fingerprint of a member's current vault key (hex SHA-256, see keys.fingerprint)."""
    k = service.get_key(db, user_id)
    return keys.fingerprint(k.public_key) if k else None


def key_info(db: Session, user_id: str) -> dict | None:
    """{user_id, public_key, alg, fingerprint, changed_at, recently_changed} of a member's current key."""
    k = service.get_key(db, user_id)
    return keys.key_dict(k) if k else None


def check_recipient(db: Session, user_id: str, fingerprint: str | None, acknowledge_key_change: bool = False) -> str:
    """Before storing something wrapped to `user_id`: the client wrapped to their current key, and knows if it changed
    in the last 72 hours. Returns the fingerprint; Conflict (409) otherwise. The key row stays locked for the caller."""
    k = service.lock_key(db, user_id)
    if k is None:
        raise Conflict("they have not set up a vault key yet")
    try:
        return keys.check_share_target(k, fingerprint, acknowledge_key_change)
    except keys.KeyConflict as exc:
        raise Conflict(str(exc)) from exc


def check_sealed_content(ciphertext: str, nonce: str, owner_wrapped_key: dict, commitment: str,
                         encrypted_meta: dict | None, limit: int) -> str:
    """Shape rules of agora-vault/v1 content with a salted commitment, for modules that keep their own ciphertext.
    Returns the normalized commitment; ValueError when a piece is not opaque protocol data."""
    wire.check_b64(ciphertext, "ciphertext", limit)
    wire.check_b64(nonce, "nonce", wire.MAX_NONCE_B64)
    wire.check_envelope(owner_wrapped_key)
    wire.check_meta(encrypted_meta, required=True)
    return wire.check_commitment(commitment)


def check_envelope(envelope: dict) -> None:
    """ValueError unless `envelope` is an agora-vault/v1 wrapped key and nothing else."""
    wire.check_envelope(envelope)


def seal_commitment(db: Session, owner_id: str, commitment: str, kind: str, meta: dict) -> str | None:
    """Timestamp a content commitment; None when sealing is not possible right now (the content is still kept)."""
    return sealing.seal_commitment(db, owner_id, commitment, kind, meta)


def max_content_bytes(method: str, path: str, blob_limit: int) -> int:
    """Largest plaintext a client can upload as ciphertext through `path` (see wire.py)."""
    return wire.max_content_bytes(method, path, blob_limit)


def entry_seal_id(db: Session, entry_id: str) -> str | None:
    e = db.get(VaultEntry, entry_id)
    return e.seal_id if e else None


def entry_owner_id(db: Session, entry_id: str) -> str | None:
    """Owner of an entry (None if unknown). Callers must not reveal anything about an entry to anyone else."""
    e = db.get(VaultEntry, entry_id)
    return e.owner_id if e else None


def export_user_data(db: Session, user_id: str) -> dict:
    """Ciphertext is exported as-is: only the user's own client can decrypt it."""
    entries = db.execute(select(VaultEntry).where(VaultEntry.owner_id == user_id)).scalars()
    shares = db.execute(select(VaultShare).where(or_(VaultShare.owner_id == user_id,
                                                     VaultShare.recipient_id == user_id))).scalars()
    access = db.execute(select(VaultAccess).where(VaultAccess.user_id == user_id)).scalars()
    key = service.get_key(db, user_id)  # not public_key(): the release gate guards it while vault is off
    return {"public_key": key.public_key if key else None,
            "entries": [service.entry_dict(db, e) for e in entries],
            "shares": [service.share_dict(s) for s in shares],
            "my_access_log": [{"entry_id": a.entry_id, "action": a.action, "at": a.at.isoformat()} for a in access],
            "recovery": recovery.export_user_data(db, user_id), **keys.export_user_data(db, user_id)}


def delete_user_data(db: Session, user_id: str) -> None:
    recovery.delete_user_data(db, user_id)
    keys.delete_user_data(db, user_id)
    for e in db.execute(select(VaultEntry).where(VaultEntry.owner_id == user_id)).scalars():
        service.delete_entry(db, e)
    for s in db.execute(select(VaultShare).where(VaultShare.recipient_id == user_id)).scalars():
        db.delete(s)
    # other people's access histories keep that something was opened, not by whom
    db.execute(update(VaultAccess).where(VaultAccess.user_id == user_id).values(user_id="deleted"))
    for k in db.execute(select(VaultKey).where(VaultKey.user_id == user_id)).scalars():
        db.delete(k)
    db.flush()


def has_recovery_backup(db: Session, user_id: str) -> bool:
    """True when the user saved a recovery-key backup of their vault key (for account security checklists)."""
    return recovery.get_backup(db, user_id) is not None


PERIODIC_JOBS = [("vault.seal_pending", service.seal_pending, 600),
                 ("vault.close_expired_recovery", recovery.close_expired, 3600),
                 ("vault.forget_dead_keys", service.forget_dead_keys, 3600)]
