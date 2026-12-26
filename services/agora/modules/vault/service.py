"""Vault logic. Never decrypts anything: content and keys arrive encrypted from clients."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import String, cast, delete, func, or_, select, update
from sqlalchemy.orm import Session, defer

from agora.core import events
from agora.core.errors import NotFound
from agora.core.ids import new_id, utcnow
from agora.core.models import User
from agora.core.notify import notify
from agora.fieldlimits import BLOB

from . import keys, sealing, wire
from .models import VaultAccess, VaultEntry, VaultKey, VaultShare

MAX_SHARE_DAYS = 90
MAX_ENTRIES = 2000  # per member
MAX_STORAGE_B64 = 300_000_000  # per member, all ciphertext together
ENTRIES_PER_DAY = 200
SHARES_PER_DAY = 50
PROOF_CHECKS_PER_DAY = 200
KINDS = ("idea", "data", "method", "draft", "file", "other")  # the only thing about the content the server can read
COMMIT_V2 = "hmac-sha256-salted/v2"  # keyed, salted commitment: no dictionary test without the secret salt
COMMIT_LEGACY = "sha256"  # unkeyed SHA-256 of the plaintext: old entries stay readable and flagged legacy
COMMIT_ALGS = (COMMIT_V2, COMMIT_LEGACY)
LEGACY_ENV = "AGORA_VAULT_ALLOW_LEGACY_COMMITMENT"
SHARED_LINK = "/vault?tab=shared"


class RateLimited(Exception):
    """429."""


def legacy_commitment_allowed() -> bool:
    """New entries with the unkeyed legacy commitment are refused unless the operator sets
    AGORA_VAULT_ALLOW_LEGACY_COMMITMENT=1 (a compatibility window for app versions that predate v2). Existing
    legacy entries are always readable; nothing here rewrites or erases them."""
    import os

    return os.environ.get(LEGACY_ENV, "").strip().lower() in ("1", "true", "yes", "on")


def aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _is_connected(db: Session, a: str, b: str) -> bool:
    try:
        from agora.modules.requests import api as requests_api
    except Exception:  # noqa: BLE001 - module missing: fail closed
        return False
    return bool(requests_api.are_connected(db, a, b))


def _is_blocked(db: Session, a: str, b: str) -> bool:
    try:
        from agora.modules.moderation import api as moderation_api
    except Exception:  # noqa: BLE001 - the block check cannot run: fail closed (treated as blocked)
        return True
    return bool(moderation_api.is_blocked(db, a, b))


def _may_reach(db: Session, a: str, b: str) -> bool:
    """The shared contact rule (both accounts active and past the age check, no block, younger-member rule)."""
    try:
        from agora.modules.moderation import api as moderation_api
    except Exception:  # noqa: BLE001 - the check cannot run: fail closed
        return False
    return not _is_blocked(db, a, b) and bool(moderation_api.may_reach(db, a, b))


def may_share(db: Session, a: str, b: str) -> bool:
    """Checked when a share is made AND every time it is opened."""
    return _is_connected(db, a, b) and _may_reach(db, a, b)


def can_see_key(db: Session, viewer: str, owner: str) -> bool:
    return viewer == owner or may_share(db, viewer, owner)


def lock_member(db: Session, user_id: str) -> None:
    """Serialize this member's check-then-write steps (first key, backup, contacts, recovery) until the transaction ends."""
    db.execute(select(User.id).where(User.id == user_id).with_for_update())


def allow(db: Session, user_id: str, action: str, limit: int) -> None:
    from agora.modules.moderation import api as moderation_api

    if not moderation_api.allow_action(db, user_id, action, limit, 86_400):
        raise RateLimited("you have done this many times today; try again tomorrow")


def names_for(db: Session, viewer: str, user_ids: set[str]) -> dict[str, str]:
    """Names as `viewer` may see them; people they may no longer see are left out."""
    from agora.modules.profile import api as profile_api

    return profile_api.visible_names(db, user_ids, viewer) if user_ids else {}


def set_key(db: Session, user_id: str, public_key: str, expected_fingerprint: str | None = None,
            recent_auth: bool = False) -> VaultKey:
    """See keys.set_key (first registration, or a guarded, announced replacement)."""
    return keys.set_key(db, user_id, public_key, expected_fingerprint, recent_auth)[0]


def get_key(db: Session, user_id: str) -> VaultKey | None:
    return keys.get_key(db, user_id)


def lock_key(db: Session, user_id: str) -> VaultKey | None:
    return db.execute(select(VaultKey).where(VaultKey.user_id == user_id).with_for_update()
                      .execution_options(populate_existing=True)).scalar_one_or_none()


def create_entry(db: Session, owner_id: str, ciphertext: str, nonce: str, owner_wrapped_key: dict, sha256: str,
                 kind: str = "idea", encrypted_meta: dict | None = None,
                 commit_alg: str = COMMIT_V2) -> VaultEntry:
    """`sha256` is the client's content commitment (see commit_alg). The server cannot check it either way."""
    sha256 = wire.check_commitment(sha256)
    if commit_alg not in COMMIT_ALGS:
        raise ValueError(f"commit_alg must be one of {', '.join(COMMIT_ALGS)}")
    if commit_alg == COMMIT_LEGACY and not legacy_commitment_allowed():
        raise ValueError("this app version seals entries in an older, weaker way that is no longer accepted: "
                         "update the app and try again")
    wire.check_meta(encrypted_meta, required=commit_alg == COMMIT_V2)
    wire.check_b64(ciphertext, "ciphertext", BLOB)
    wire.check_b64(nonce, "nonce", wire.MAX_NONCE_B64)
    wire.check_envelope(owner_wrapped_key)
    allow(db, owner_id, "vault.entry", ENTRIES_PER_DAY)
    count, used = db.execute(select(func.count(), func.coalesce(func.sum(func.length(VaultEntry.ciphertext)), 0))
                             .where(VaultEntry.owner_id == owner_id)).one()
    if count >= MAX_ENTRIES or used + len(ciphertext) > MAX_STORAGE_B64:
        raise ValueError("your vault is full: delete entries you no longer need")
    entry = VaultEntry(owner_id=owner_id, kind=kind if kind in KINDS else "other", ciphertext=ciphertext, nonce=nonce,
                       owner_wrapped_key=owner_wrapped_key, encrypted_meta=encrypted_meta, sha256=sha256,
                       commit_alg=commit_alg)
    db.add(entry)
    db.flush()
    seal_entry(db, entry)
    events.publish(db, "vault.entry_created", {"entry_id": entry.id, "owner_id": owner_id, "seal_id": entry.seal_id})
    return entry


def seal_entry(db: Session, e: VaultEntry) -> bool:
    e.seal_id = sealing.seal_commitment(db, e.owner_id, e.sha256, "vault_entry",
                                        {"vault_entry_id": e.id, "commit_alg": e.commit_alg})
    db.flush()
    return e.seal_id is not None


def seal_pending(db: Session, limit: int = 100) -> int:
    """Job: seal entries whose seal could not be made when they were saved."""
    rows = db.execute(select(VaultEntry).options(defer(VaultEntry.ciphertext)).where(VaultEntry.seal_id.is_(None))
                      .order_by(VaultEntry.created_at).limit(limit)).scalars().all()
    n = 0
    for e in rows:
        if not seal_entry(db, e):
            break  # sealing is still unavailable: try again at the next run
        n += 1
    return n


def forget_dead_keys(db: Session) -> int:
    """Job: entry keys wrapped for shares that ended or were stopped open nothing any more, so they are not kept."""
    dead = or_(VaultShare.revoked_at.is_not(None), VaultShare.expires_at <= utcnow())
    done = db.execute(update(VaultShare).where(dead, cast(VaultShare.wrapped_key, String) != "{}")
                      .values(wrapped_key={}).execution_options(synchronize_session=False))
    return done.rowcount  # type: ignore[attr-defined]


def list_entries(db: Session, owner_id: str, limit: int, offset: int) -> list[dict]:
    """Newest first, without the ciphertext (it can be megabytes): titles need only the wrapped key and the meta."""
    rows = db.execute(select(VaultEntry).options(defer(VaultEntry.ciphertext)).where(VaultEntry.owner_id == owner_id)
                      .order_by(VaultEntry.created_at.desc(), VaultEntry.id).limit(limit).offset(offset)).scalars().all()
    active = dict(db.execute(select(VaultShare.entry_id, func.count()).where(
        VaultShare.entry_id.in_([e.id for e in rows]), VaultShare.revoked_at.is_(None),
        VaultShare.expires_at > utcnow()).group_by(VaultShare.entry_id)).all()) if rows else {}
    return [{**entry_dict(db, e, include_content=False), "active_shares": active.get(e.id, 0)} for e in rows]


def entry_dict(db: Session, e: VaultEntry, include_content: bool = True) -> dict:
    d = {"id": e.id, "kind": e.kind, "sha256": e.sha256, **commit_info(e), "seal_id": e.seal_id,
         "created_at": aware(e.created_at).isoformat(),  # type: ignore[union-attr]
         "encrypted_meta": e.encrypted_meta, "owner_wrapped_key": e.owner_wrapped_key,
         "timestamp": sealing.timestamp_of(db, e.seal_id)}
    if include_content:
        d.update({"ciphertext": e.ciphertext, "nonce": e.nonce})
    return d


def rewrap_entry(db: Session, e: VaultEntry, owner_wrapped_key: dict) -> None:
    """The owner re-wrapped the entry key to their current vault key (after a key replacement). Content, commitment
    and seal stay as they are."""
    wire.check_envelope(owner_wrapped_key)
    e.owner_wrapped_key = owner_wrapped_key
    db.flush()


def commit_info(e: VaultEntry) -> dict:
    alg = e.commit_alg or COMMIT_LEGACY
    return {"commit_alg": alg, "commitment_legacy": alg != COMMIT_V2}


def lock_entry(db: Session, entry_id: str, owner_id: str) -> VaultEntry:
    """The caller's own entry, locked: sharing and deleting the same entry at once cannot leave a share behind."""
    e = db.execute(select(VaultEntry).options(defer(VaultEntry.ciphertext))
                   .where(VaultEntry.id == entry_id, VaultEntry.owner_id == owner_id)
                   .with_for_update()).scalar_one_or_none()
    if e is None:
        raise NotFound("entry not found")
    return e


def delete_entry(db: Session, e: VaultEntry) -> None:
    """Ciphertext, wrapped keys, shares and the access history go."""
    for s in db.execute(select(VaultShare).where(VaultShare.entry_id == e.id)).scalars():
        db.delete(s)
    db.execute(delete(VaultAccess).where(VaultAccess.entry_id == e.id))
    # The seal (commitment + timestamp) stays as evidence. For a v2 entry the commitment is keyed with a salt that
    # existed only inside this entry's encrypted_meta, so once the entry is gone nobody can test guesses against it.
    # A legacy ("sha256") seal keeps its unkeyed hash: the append-only chain and external timestamps commit to it,
    # so it cannot be erased without destroying the evidence (docs/NEEDS_HUMAN.md, Kimi H3).
    db.delete(e)
    db.flush()


def create_share(db: Session, entry: VaultEntry, recipient_id: str, wrapped_key: dict,
                 expires_at: datetime | None, expires_in_hours: int | None,
                 recipient_fingerprint: str | None = None, acknowledge_key_change: bool = False) -> VaultShare:
    if recipient_id == entry.owner_id:
        raise ValueError("cannot share with yourself")
    if not may_share(db, entry.owner_id, recipient_id):
        raise PermissionError("you can only share with a connection")
    now = utcnow()
    # locked: a key replacement running at the same moment either sees this share (and marks it) or is seen here
    rkey = lock_key(db, recipient_id)
    if rkey is None:
        raise ValueError("recipient has not registered a vault key")
    fp = keys.check_share_target(rkey, recipient_fingerprint, acknowledge_key_change)
    live = [s for s in db.execute(select(VaultShare).where(
        VaultShare.entry_id == entry.id, VaultShare.recipient_id == recipient_id, VaultShare.revoked_at.is_(None))).scalars()
        if share_state(s, now) == "active"]
    for s in live:
        if s.wrapped_key == wrapped_key:  # wrapping is random: only the same request sent twice looks the same
            return s
    wire.check_envelope(wrapped_key)
    exp = aware(expires_at) if expires_at else now + timedelta(hours=expires_in_hours or 72)
    if exp <= now or exp > now + timedelta(days=MAX_SHARE_DAYS, minutes=1):  # type: ignore[operator]
        raise ValueError(f"expiry must be in the future and within {MAX_SHARE_DAYS} days")
    allow(db, entry.owner_id, "vault.share", SHARES_PER_DAY)
    # one live share per person and entry: sharing again replaces the earlier one (its time limit and key)
    for old in live:
        old.revoked_at = now
    share = VaultShare(entry_id=entry.id, owner_id=entry.owner_id, recipient_id=recipient_id, wrapped_key=wrapped_key,
                       expires_at=exp, watermark_id=new_id("wm"), view_only=True, recipient_fingerprint=fp)
    db.add(share)
    db.flush()
    events.publish(db, "vault.shared", {"share_id": share.id, "entry_id": entry.id, "owner_id": entry.owner_id,
                                        "recipient_id": recipient_id})
    notify(db, recipient_id, "vault.shared", "Something was shared with you in the Idea Vault",
           "View-only, for a limited time.", {"share_id": share.id, "link": SHARED_LINK})
    return share


def share_state(s: VaultShare, now: datetime | None = None) -> str:
    now = now or utcnow()
    if s.revoked_at:
        return "revoked"
    if aware(s.expires_at) <= now:  # type: ignore[operator]
        return "expired"
    return "active"


def share_dict(s: VaultShare) -> dict:
    return {"id": s.id, "entry_id": s.entry_id, "owner_id": s.owner_id, "recipient_id": s.recipient_id,
            "created_at": aware(s.created_at).isoformat(),  # type: ignore[union-attr]
            "expires_at": aware(s.expires_at).isoformat(),  # type: ignore[union-attr]
            "revoked_at": aware(s.revoked_at).isoformat() if s.revoked_at else None,  # type: ignore[union-attr]
            "state": share_state(s), "view_only": s.view_only, "watermark_id": s.watermark_id,
            "recipient_fingerprint": s.recipient_fingerprint,
            # the recipient replaced the key this share was wrapped to: they may no longer be able to open it
            "recipient_key_changed": s.recipient_key_retired_at is not None}


def shares_of_entry(db: Session, e: VaultEntry) -> list[dict]:
    """The owner's list, newest first: who, until when, how often it was opened. `state` is what the recipient would
    really meet: "unavailable" when the two are no longer connected (or blocked, or the account is gone)."""
    rows = db.execute(select(VaultShare).where(VaultShare.entry_id == e.id)
                      .order_by(VaultShare.created_at.desc()).limit(200)).scalars().all()
    names = names_for(db, e.owner_id, {s.recipient_id for s in rows})
    views = {sid: (n, at) for sid, n, at in db.execute(
        select(VaultAccess.share_id, func.count(), func.max(VaultAccess.at))
        .where(VaultAccess.entry_id == e.id, VaultAccess.action == "view").group_by(VaultAccess.share_id))}
    allowed = {rid: may_share(db, e.owner_id, rid) for rid in {s.recipient_id for s in rows if share_state(s) == "active"}}
    out = []
    for s in rows:
        n, at = views.get(s.id, (0, None))
        d = share_dict(s)
        if d["state"] == "active" and not allowed[s.recipient_id]:
            d["state"] = "unavailable"
        out.append({**d, "recipient_name": names.get(s.recipient_id), "views": n,
                    "last_viewed_at": aware(at).isoformat() if at else None})  # type: ignore[union-attr]
    return out


def shared_with(db: Session, user_id: str) -> list[dict]:
    """Shares `user_id` can open right now, newest first."""
    rows = db.execute(select(VaultShare).where(VaultShare.recipient_id == user_id, VaultShare.revoked_at.is_(None),
                                               VaultShare.expires_at > utcnow())
                      .order_by(VaultShare.created_at.desc()).limit(200)).scalars().all()
    owners = {s.owner_id for s in rows}
    allowed = {o for o in owners if may_share(db, o, user_id)}
    names = names_for(db, user_id, allowed)
    return [{**share_dict(s), "owner_name": names.get(s.owner_id)} for s in rows if s.owner_id in allowed]


def revoke_between(db: Session, a: str, b: str) -> int:
    """End every live share between two people (a block): unblocking and connecting again must not bring them back."""
    n = 0
    for s in db.execute(select(VaultShare).where(
            VaultShare.revoked_at.is_(None), ((VaultShare.owner_id == a) & (VaultShare.recipient_id == b))
            | ((VaultShare.owner_id == b) & (VaultShare.recipient_id == a)))).scalars():
        s.revoked_at = utcnow()
        n += 1
    db.flush()
    return n


def log_access(db: Session, entry_id: str, share_id: str | None, user_id: str, action: str) -> None:
    db.add(VaultAccess(entry_id=entry_id, share_id=share_id, user_id=user_id, action=action))
    db.flush()


def open_share(db: Session, share: VaultShare, user_id: str) -> dict:
    state = share_state(share)
    if state == "active" and not may_share(db, share.owner_id, user_id):
        state = "unavailable"  # blocked, no longer connected, or an account that is not active
    if state != "active":
        log_access(db, share.entry_id, share.id, user_id, f"denied_{state}")
        raise PermissionError(f"share is {state}")
    entry = db.get(VaultEntry, share.entry_id)
    if entry is None:
        raise LookupError("entry gone")
    log_access(db, entry.id, share.id, user_id, "view")
    return {"share_id": share.id, "entry_id": entry.id, "kind": entry.kind, "sha256": entry.sha256,
            **commit_info(entry), "seal_id": entry.seal_id, "ciphertext": entry.ciphertext, "nonce": entry.nonce,
            "encrypted_meta": entry.encrypted_meta, "wrapped_key": share.wrapped_key, "view_only": True,
            "watermark_id": share.watermark_id, "expires_at": aware(share.expires_at).isoformat(),  # type: ignore[union-attr]
            "recipient_fingerprint": share.recipient_fingerprint,
            "recipient_key_changed": share.recipient_key_retired_at is not None,
            "notice": "View-only, watermarked and expiring. Show the watermark id on every rendered page."}


def access_log(db: Session, e: VaultEntry, limit: int = 200) -> list[dict]:
    """The last `limit` times the encrypted copy was handed out or refused, oldest first. "view" means the server
    delivered the ciphertext and wrapped key: it cannot know whether the person read it, or how often after that."""
    rows = db.execute(select(VaultAccess).where(VaultAccess.entry_id == e.id)
                      .order_by(VaultAccess.at.desc()).limit(limit)).scalars().all()
    names = names_for(db, e.owner_id, {a.user_id for a in rows})
    return [{"user_id": a.user_id, "name": names.get(a.user_id), "share_id": a.share_id, "action": a.action,
             "at": aware(a.at).isoformat()} for a in reversed(rows)]  # type: ignore[union-attr]
