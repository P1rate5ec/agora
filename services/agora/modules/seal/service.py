"""Seal logic: fingerprint, optional server-side encryption, timestamp, conditional release."""
from __future__ import annotations

import hashlib
import hmac
import logging
import re
from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from agora.core import events, sideeffects
from agora.core.ids import new_id, utcnow

from . import crypto, policy, signing, timestamping
from .models import ChainEntry, Proof, Seal

log = logging.getLogger("agora.seal")
HEX64 = re.compile(r"^[0-9a-f]{64}$")
STATEMENT = ("This proof shows that content with this SHA-256 fingerprint existed no later than the timestamp. "
             "It is evidence of existence and timing, not a patent, copyright registration or legal advice.")


COMMIT_PLAIN, COMMIT_SALTED = "sha256", "hmac-sha256-salted/v1"
COMMIT_ALGS = (COMMIT_PLAIN, COMMIT_SALTED)
STAMP_EXTERNAL = "seal.stamp_external"
_iso = policy.iso
normalize_policy = policy.normalize


def salted_commitment(content_sha256: str, salt_hex: str) -> str:
    """The blinded value of a seal: hex HMAC-SHA256(key = 32-byte code, "agora-seal/v2|commit|" + content SHA-256 bytes).
    Without the code nobody can test guesses of a short or predictable text against the sealed value."""
    return hmac.new(bytes.fromhex(salt_hex), b"agora-seal/v2|commit|" + bytes.fromhex(content_sha256),
                    hashlib.sha256).hexdigest()


def _create(db: Session, owner_id: str, sha256_hex: str, kind: str, meta: dict | None,
            release_policy: dict | None, payload: bytes | None, commit_alg: str = COMMIT_PLAIN,
            origin: str = "system", salt: str | None = None) -> Seal:
    sha256_hex = sha256_hex.lower()
    if not HEX64.match(sha256_hex):
        raise ValueError("sha256 must be 64 hex characters")
    if commit_alg not in COMMIT_ALGS:
        raise ValueError(f"commit_alg must be one of {', '.join(COMMIT_ALGS)}")
    if salt is not None and (commit_alg != COMMIT_SALTED or not HEX64.match(salt)):
        raise ValueError("salt must be 64 hex characters and goes with a salted seal")
    now = utcnow()
    seal = Seal(id=new_id("seal"), owner_id=owner_id, kind=kind[:64], sha256=sha256_hex, meta=meta or {},
                release_policy=normalize_policy(release_policy), approvals=[], stamped_at=_iso(now),
                commit_alg=commit_alg, origin=origin)
    if salt is not None:
        seal.salt_sealed = crypto.wrap_text(seal.id, salt)
    if payload is not None:
        enc = crypto.encrypt(seal.id, payload)
        seal.ciphertext, seal.nonce = enc["ciphertext"], enc["nonce"]  # type: ignore[assignment]
        seal.wrapped_key, seal.key_nonce = enc["wrapped_key"], enc["key_nonce"]  # type: ignore[assignment]
        seal.key_version = enc["key_version"]  # type: ignore[assignment]
    db.add(seal)
    db.flush()
    external = False
    for ts in timestamping.configured_timestampers():
        status, data = ts.stamp(db, seal.id, sha256_hex, seal.stamped_at)
        external = external or status == "pending"
        db.add(Proof(seal_id=seal.id, method=ts.method, status=status, data=data))
    db.flush()
    if external:  # the network call happens after commit, never while this transaction holds the chain lock
        sideeffects.enqueue(db, STAMP_EXTERNAL, {"seal_id": seal.id}, key=f"{STAMP_EXTERNAL}:{seal.id}")
    events.publish(db, "seal.created", {"seal_id": seal.id, "owner_id": owner_id, "kind": seal.kind,
                                        "sha256": sha256_hex})
    return seal


def seal_payload(db: Session, owner_id: str, payload: bytes, kind: str, meta: dict | None = None,
                 store_ciphertext: bool = False, release_policy: dict | None = None) -> Seal:
    sha = hashlib.sha256(payload).hexdigest()
    return _create(db, owner_id, sha, kind, meta, release_policy, payload if store_ciphertext else None)


def seal_hash(db: Session, owner_id: str, sha256_hex: str, kind: str, meta: dict | None = None,
              release_policy: dict | None = None, commit_alg: str = COMMIT_PLAIN, salt: str | None = None) -> Seal:
    return _create(db, owner_id, sha256_hex, kind, meta, release_policy, None, commit_alg, salt=salt)


def proofs_for(db: Session, seal_id: str) -> list[Proof]:
    return list(db.execute(select(Proof).where(Proof.seal_id == seal_id).order_by(Proof.created_at)).scalars())


def timestamp_summary(db: Session, seal: Seal) -> dict:
    out: dict = {"at": seal.stamped_at, "methods": {}}
    for p in proofs_for(db, seal.id):
        out["methods"][p.method] = p.status
        if p.method == "local_chain":
            out["chain_seq"] = p.data.get("seq")
            out["chain_entry_hash"] = p.data.get("entry_hash")
    return out


def to_dict(db: Session, seal: Seal) -> dict:
    return {
        "seal_id": seal.id, "owner_id": seal.owner_id, "kind": seal.kind, "sha256": seal.sha256,
        "meta": seal.meta or {}, "created_at": seal.stamped_at, "release_policy": seal.release_policy,
        "approvals": seal.approvals or [], "released": is_released(seal), "released_at": seal.released_at,
        "commit_alg": seal.commit_alg, "origin": seal.origin,
        "has_ciphertext": seal.ciphertext is not None, "timestamp": timestamp_summary(db, seal),
    }


def policy_satisfied(seal: Seal, now: datetime | None = None) -> bool:
    return policy.satisfied(seal.release_policy, seal.approvals, now or utcnow())


def is_released(seal: Seal) -> bool:
    return seal.released_at is not None or policy_satisfied(seal)


def lock(db: Session, seal: Seal) -> Seal:
    """Re-read the row under a lock: approvals live in one JSON value, so two approvers must not overwrite each other."""
    db.flush()
    db.refresh(seal, with_for_update=db.get_bind().dialect.name == "postgresql")
    return seal


def approve(db: Session, seal: Seal, user_id: str) -> Seal:
    if user_id not in ((seal.release_policy or {}).get("approvers") or []):
        raise PermissionError("not an approver for this seal")
    lock(db, seal)
    if not any(a["user_id"] == user_id for a in seal.approvals or []):
        seal.approvals = [*(seal.approvals or []), {"user_id": user_id, "at": _iso(utcnow())}]
    mark_if_released(db, seal)
    db.flush()
    return seal


def mark_if_released(db: Session, seal: Seal) -> bool:
    """Record the release once. True only for the call that recorded it (`seal.released` is published once)."""
    if seal.released_at is not None or not policy_satisfied(seal):
        return False
    lock(db, seal)
    if seal.released_at is not None or not policy_satisfied(seal):
        return False
    seal.released_at = _iso(utcnow())
    db.flush()
    events.publish(db, "seal.released", {"seal_id": seal.id, "owner_id": seal.owner_id, "kind": seal.kind})
    return True


def decrypt_payload(seal: Seal) -> bytes | None:
    if seal.ciphertext is None or seal.nonce is None or seal.wrapped_key is None or seal.key_nonce is None:
        return None
    return crypto.decrypt(seal.id, seal.ciphertext, seal.nonce, seal.wrapped_key, seal.key_nonce,
                          seal.key_version)


def rewrap_keys(db: Session, limit: int = 500) -> int:
    version = crypto.server_key()[1]
    rows = db.execute(select(Seal).where(or_(
        Seal.wrapped_key.is_not(None) & (Seal.key_version != version),
        Seal.salt_sealed.is_not(None) & ~Seal.salt_sealed.startswith(f"{version}:", autoescape=True))).limit(limit)).scalars().all()
    for seal in rows:
        if seal.wrapped_key is not None and seal.key_nonce is not None:
            seal.wrapped_key, seal.key_nonce, seal.key_version = crypto.rewrap(seal.id, seal.wrapped_key, seal.key_nonce,
                                                                               seal.key_version)
        if seal.salt_sealed:
            seal.salt_sealed = crypto.wrap_text(seal.id, crypto.unwrap_text(seal.id, seal.salt_sealed))
    db.flush()
    return len(rows)


def _intact(entry: ChainEntry, seal: Seal) -> bool:
    """Never sign a row that was changed after sealing."""
    return (entry.sha256 == seal.sha256 and entry.at == seal.stamped_at and entry.entry_hash ==
            timestamping.chain_entry_hash(entry.seq, entry.prev_hash, entry.sha256, entry.seal_id, entry.at))


def proof_bundle(db: Session, seal: Seal, salt: str | None = None) -> dict:
    """The self-contained proof file. `salt` (the blinding code) is added only for the owner."""
    entry = db.execute(select(ChainEntry).where(ChainEntry.seal_id == seal.id)).scalar_one_or_none()
    head = db.execute(select(ChainEntry).order_by(ChainEntry.seq.desc()).limit(1)).scalar_one_or_none()
    proofs = [{"method": p.method, "status": p.status, "data": p.data} for p in proofs_for(db, seal.id)]
    return {
        "format": "agora-seal-proof/v1",
        "seal_id": seal.id, "kind": seal.kind, "sha256": seal.sha256, "hash_algorithm": "sha256",
        "sealed_at": seal.stamped_at,
        "blinding": {"commit_alg": seal.commit_alg, "salt": salt},
        "proofs": proofs, "sandbox": any((p["data"] or {}).get("sandbox") for p in proofs),
        "signature": signing.sign_entry(entry.entry_hash) if entry and _intact(entry, seal) else None,
        "chain": {"entry_seq": entry.seq if entry else None,
                  "head_seq": head.seq if head else None, "head_hash": head.entry_hash if head else None,
                  "rule": "entry_hash = sha256('agora-seal-chain/v1|seq|prev_hash|sha256|seal_id|at')"},
        "how_to_verify": "Open this file on Agora's Seals page (Check a file) with the original file; everything is "
                         "computed in the browser. By hand: recompute SHA-256 of the content (for a blinded seal, "
                         "sha256 = HMAC-SHA256(salt, 'agora-seal/v2|commit|' + SHA-256 bytes)), then entry_hash from "
                         "the local_chain fields, then the Ed25519 signature over 'agora-seal-signature/v1|entry_hash'. "
                         "verify.py (standard library only) does all of it; `openssl ts -verify` checks rfc3161 "
                         "tokens and the `ots` client checks the .ots file in opentimestamps.",
        "statement": STATEMENT,
    }


def _upgrade(p: Proof) -> bool:
    ts = timestamping.timestamper_for(p.method)
    if ts is None:
        return False
    try:
        status, data = ts.upgrade(dict(p.data or {}))
    except Exception:  # noqa: BLE001
        log.warning("proof upgrade failed for %s", p.id)
        status, data = p.status, p.data
    done = status == "complete" and p.status != "complete"
    p.data, p.status, p.updated_at = data, status, utcnow()
    return done


@sideeffects.handler(STAMP_EXTERNAL)
def _stamp_external(db: Session, payload: dict) -> None:
    """First try, right after commit. A calendar or authority that is down is tried again by the hourly job."""
    for p in proofs_for(db, payload["seal_id"]):
        if p.status == "pending":
            _upgrade(p)
    db.flush()


def upgrade_pending_proofs(db: Session, limit: int = 200) -> int:
    """Job: try to complete pending/failed external proofs, longest untouched first, so one that never completes
    cannot keep the others waiting. Returns how many changed to complete."""
    rows = db.execute(select(Proof).where(Proof.status.in_(("pending", "failed"))).order_by(Proof.updated_at)
                      .limit(limit)).scalars()
    done = sum(_upgrade(p) for p in list(rows))
    db.flush()
    return done
