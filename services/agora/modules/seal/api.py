"""Functions other modules may call. See README.md."""
from __future__ import annotations

import hashlib
import hmac
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import member, policy, service, timestamping
from .crypto import KeyUnavailable
from .models import Seal, SealPerson
from .service import COMMIT_SALTED, salted_commitment
from .verify import verify_bundle as verify_bundle  # noqa: PLC0414 - re-export


def _out(db: Session, seal: Seal) -> dict:
    return service.to_dict(db, seal)


def seal_payload(db: Session, owner_id: str, payload: bytes, kind: str, meta: dict | None = None,
                 store_ciphertext: bool = False, release_policy: dict | None = None) -> dict:
    """Fingerprint `payload` (SHA-256), optionally store it server-encrypted (NOT end-to-end), timestamp it."""
    return _out(db, service.seal_payload(db, owner_id, payload, kind, meta, store_ciphertext, release_policy))


def seal_hash(db: Session, owner_id: str, sha256_hex: str, kind: str, meta: dict | None = None,
              release_policy: dict | None = None, commit_alg: str = service.COMMIT_PLAIN, salt: str | None = None) -> dict:
    """Hash-only seal: the content never reaches the server. Seals made here belong to the calling module: their
    approvals and release go through this file, not through the member routes. For short or guessable content pass
    `salted_commitment(sha256, salt)` with `commit_alg=COMMIT_SALTED`; `salt` is kept encrypted for the owner's proof file
    (`KeyUnavailable` when this server has no key)."""
    return _out(db, service.seal_hash(db, owner_id, sha256_hex, kind, meta, release_policy, commit_alg, salt))


def get_seal(db: Session, seal_id: str) -> dict | None:
    seal = db.get(Seal, seal_id)
    return _out(db, seal) if seal else None


def verify_payload(db: Session, seal_id: str, payload: bytes) -> bool:
    seal = db.get(Seal, seal_id)
    return bool(seal) and hmac.compare_digest(hashlib.sha256(payload).hexdigest(), seal.sha256)  # type: ignore[union-attr]


def verify_hash(db: Session, seal_id: str, sha256_hex: str) -> bool:
    seal = db.get(Seal, seal_id)
    return bool(seal) and hmac.compare_digest(sha256_hex.lower(), seal.sha256)  # type: ignore[union-attr]


def approve_release(db: Session, seal_id: str, user_id: str) -> dict:
    """Record `user_id`'s approval. Raises LookupError (no seal) or PermissionError (not an approver)."""
    seal = db.get(Seal, seal_id)
    if seal is None:
        raise LookupError("seal not found")
    return _out(db, service.approve(db, seal, user_id))


def is_released(db: Session, seal_id: str) -> bool:
    seal = db.get(Seal, seal_id)
    if seal is None:
        return False
    service.mark_if_released(db, seal)
    return service.is_released(seal)


def release_payload(db: Session, seal_id: str) -> bytes | None:
    """Plaintext of a server-encrypted seal once its release policy is met; else None.
    The caller is responsible for checking who may receive it."""
    seal = db.get(Seal, seal_id)
    if seal is None or not is_released(db, seal_id):
        return None
    return service.decrypt_payload(seal)


def owner_payload(db: Session, seal_id: str, user_id: str) -> bytes | None:
    """The owner can always read back their own server-encrypted payload."""
    seal = db.get(Seal, seal_id)
    if seal is None or seal.owner_id != user_id:
        return None
    return service.decrypt_payload(seal)


def proof_bundle(db: Session, seal_id: str) -> dict | None:
    seal = db.get(Seal, seal_id)
    return service.proof_bundle(db, seal) if seal else None


def verify_chain(db: Session) -> dict:
    return timestamping.verify_chain(db)


def upgrade_pending_proofs(db: Session, limit: int = 200) -> int:
    """Job function (hourly): complete pending external timestamps, then open the member seals whose date or check-in
    rule is due (`member.run_due`). Returns how many timestamps were completed."""
    done = service.upgrade_pending_proofs(db, limit)
    member.run_due(db)
    return done


def rewrap_keys(db: Session, limit: int = 500) -> int:
    """After a key rotation: move stored content and secret codes to the current server key. Run until it returns 0,
    then the old key may be dropped from AGORA_SEAL_SERVER_KEYS_OLD (keep it to keep verifying old signatures)."""
    return service.rewrap_keys(db, limit)


def export_user_data(db: Session, user_id: str) -> dict:
    seals = db.execute(select(Seal).where(Seal.owner_id == user_id)).scalars().all()
    named = db.execute(select(SealPerson).where(SealPerson.user_id == user_id)).scalars().all()
    recipient = [n.seal_id for n in named if n.role == "recipient" and (s := db.get(Seal, n.seal_id)) is not None
                 and service.is_released(s)]  # one still sealed stays its owner's secret
    return {"seals": [service.to_dict(db, s) for s in seals],
            "approver_on": [n.seal_id for n in named if n.role == "approver"], "released_to_you": recipient}


def delete_user_data(db: Session, user_id: str) -> int:
    """On account deletion: drop stored ciphertext/keys, the secret code, meta and release rules, keep the sealed value
    and its chain entry (the chain must stay append-only). Owner id becomes "deleted"."""
    n = 0
    for s in db.execute(select(Seal).where(Seal.owner_id == user_id)).scalars().all():
        member.scrub(db, s)
        n += 1
    member.forget_named(db, user_id)
    return n


def on_switched_on(db: Session, off_since: datetime, now: datetime) -> None:
    """Nobody could check in while seals were off, and the first notices after a pause are quiet (in the app only). So
    the switch counts as a check-in: every check-in rule starts a full new period, and its next warning goes out as
    usual. Date rules and approvals are not touched (core/release_resume.py)."""
    for s in db.execute(select(Seal).where(Seal.released_at.is_(None), Seal.owner_id != "deleted")).scalars().all():
        pol = s.release_policy or {}
        if pol.get("type") == "inactivity":
            s.release_policy = {**pol, "last_check_in": policy.iso(now), "warned_at": None}
    db.flush()


__all__ = [
    "COMMIT_SALTED",
    "KeyUnavailable",
    "approve_release",
    "delete_user_data",
    "export_user_data",
    "get_seal",
    "is_released",
    "on_switched_on",
    "owner_payload",
    "proof_bundle",
    "release_payload",
    "rewrap_keys",
    "salted_commitment",
    "seal_hash",
    "seal_payload",
    "upgrade_pending_proofs",
    "verify_bundle",
    "verify_chain",
    "verify_hash",
    "verify_payload",
]
