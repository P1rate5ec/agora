"""Vault key recovery: recovery-key backup, trusted contacts (Shamir shares) and recovery requests.

The server only stores and relays opaque client-made data: the backup ciphertext, shares wrapped to each contact's
vault public key, and shares re-wrapped to a requester's temporary key. It never sees the recovery key, a share or
the identity key. Protocol: README.md "Key recovery". Python client reference: recovery_protocol.py.
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify

from .models import (
    VaultBackup,
    VaultRecoveryRequest,
    VaultRecoveryResponse,
    VaultRecoverySet,
    VaultRecoveryShare,
)
from .protocol import is_valid_public_key
from .service import aware, get_key, lock_member, may_share
from .wire import check_b64, check_envelope

BACKUP_VERSION = 1
MAX_BACKUP_B64 = 64_000  # an identity key plus a few device seeds is a few KB
MIN_CONTACTS, MAX_CONTACTS = 3, 5
WAITING_PERIOD = timedelta(hours=24)
REQUEST_TTL = timedelta(days=7)
MAX_REQUESTS_PER_WEEK = 3
SETTINGS_LINK = "/settings/account#vault-recovery"  # where the owner and the trusted contacts answer


class RecoveryConflict(Exception):
    """409: state does not allow this (an open request exists, already answered, ...)."""


class RateLimited(Exception):
    """429."""


# ---------- backup ----------

def get_backup(db: Session, user_id: str) -> VaultBackup | None:
    return db.execute(select(VaultBackup).where(VaultBackup.user_id == user_id)).scalar_one_or_none()


def put_backup(db: Session, user_id: str, ciphertext: str, nonce: str, key_check: str, version: int) -> VaultBackup:
    if version != BACKUP_VERSION:
        raise ValueError(f"unsupported backup version {version}")
    if len(ciphertext) > MAX_BACKUP_B64:
        raise ValueError("backup too large")
    for value, field in ((ciphertext, "ciphertext"), (nonce, "nonce"), (key_check, "key_check")):
        check_b64(value, field)
    lock_member(db, user_id)
    row = get_backup(db, user_id)
    if row is None:
        row = VaultBackup(user_id=user_id, ciphertext=ciphertext, nonce=nonce, key_check=key_check, version=version)
        db.add(row)
    else:
        if row.key_check != key_check:  # a new recovery key: shares of the old one are useless now
            delete_recovery_set(db, user_id)
            _backup_notice(db, user_id, "Your vault recovery key was replaced", "The old recovery key no longer works "
                           "and your trusted contacts were cleared.")
        row.ciphertext, row.nonce, row.key_check, row.version = ciphertext, nonce, key_check, version
    db.flush()
    return row


def delete_backup(db: Session, user_id: str, tell: bool = True) -> bool:
    row = get_backup(db, user_id)
    delete_recovery_set(db, user_id)
    if row is None:
        return False
    db.delete(row)
    db.flush()
    if tell:
        _backup_notice(db, user_id, "Vault recovery was turned off", "Your recovery key and trusted contacts no longer "
                       "work.")
    return True


def _backup_notice(db: Session, user_id: str, title: str, body: str) -> None:
    """Someone with a stolen session could take the way back in away quietly: the member is always told."""
    notify(db, user_id, "security.vault_recovery_changed", title,
           f"{body} If this was not you, change your password and sign out other sessions.", {"link": SETTINGS_LINK})


def backup_dict(b: VaultBackup) -> dict:
    return {"version": b.version, "ciphertext": b.ciphertext, "nonce": b.nonce, "key_check": b.key_check,
            "created_at": aware(b.created_at).isoformat(), "updated_at": aware(b.updated_at).isoformat()}


# ---------- trusted contacts ----------

def get_set(db: Session, owner_id: str) -> VaultRecoverySet | None:
    return db.execute(select(VaultRecoverySet).where(VaultRecoverySet.owner_id == owner_id)).scalar_one_or_none()


def _shares(db: Session, set_id: str) -> list[VaultRecoveryShare]:
    return list(db.execute(select(VaultRecoveryShare).where(VaultRecoveryShare.set_id == set_id)
                           .order_by(VaultRecoveryShare.created_at)).scalars())


def delete_recovery_set(db: Session, owner_id: str) -> None:
    s = get_set(db, owner_id)
    if s is None:
        return
    for r in _open_requests(db, owner_id):
        _close(db, r, "cancelled")
    db.execute(delete(VaultRecoveryShare).where(VaultRecoveryShare.set_id == s.id))
    db.delete(s)
    db.flush()


def can_be_contact(db: Session, owner_id: str, contact_id: str) -> bool:
    return contact_id != owner_id and may_share(db, owner_id, contact_id)


def put_contacts(db: Session, owner_id: str, threshold: int, shares: list[dict]) -> VaultRecoverySet:
    lock_member(db, owner_id)
    backup = get_backup(db, owner_id)
    if backup is None:
        raise RecoveryConflict("set up a recovery key backup first")
    if _open_requests(db, owner_id):
        raise RecoveryConflict("a recovery request is open; cancel or finish it first")
    n = len(shares)
    if not MIN_CONTACTS <= n <= MAX_CONTACTS:
        raise ValueError(f"choose {MIN_CONTACTS} to {MAX_CONTACTS} trusted contacts")
    if not 2 <= threshold <= n:
        raise ValueError("threshold must be between 2 and the number of contacts")
    ids = [str(s.get("contact_id", "")) for s in shares]
    if len(set(ids)) != n:
        raise ValueError("each contact may hold only one share")
    for s in shares:
        check_envelope(s.get("envelope"))
        cid = str(s["contact_id"])
        if not can_be_contact(db, owner_id, cid):
            raise PermissionError("trusted contacts must be your connections")
        if get_key(db, cid) is None:
            raise ValueError("every trusted contact needs a vault key")
    before = {s.contact_id for s in _shares(db, old.id)} if (old := get_set(db, owner_id)) else set()
    delete_recovery_set(db, owner_id)
    rs = VaultRecoverySet(owner_id=owner_id, threshold=threshold, key_check=backup.key_check)
    db.add(rs)
    db.flush()
    for s in shares:
        db.add(VaultRecoveryShare(set_id=rs.id, owner_id=owner_id, contact_id=str(s["contact_id"]),
                                  envelope=s["envelope"]))
    db.flush()
    for cid in ids:
        if cid not in before:  # saving the same people again must not ping them again
            notify(db, cid, "vault.recovery_contact", "You are a trusted contact",
                   "A connection chose you to help them get back into their vault if they lose their device.",
                   {"owner_id": owner_id, "link": SETTINGS_LINK})
    return rs


def set_dict(db: Session, rs: VaultRecoverySet) -> dict:
    backup = get_backup(db, rs.owner_id)
    return {"threshold": rs.threshold, "updated_at": aware(rs.updated_at).isoformat(),
            "matches_backup": bool(backup and backup.key_check == rs.key_check),
            "contacts": [{"contact_id": s.contact_id, "display_name": _name(db, s.contact_id),
                          # False: no longer connected (or blocked, or gone), so they could not help any more
                          "can_help": can_be_contact(db, rs.owner_id, s.contact_id)}
                         for s in _shares(db, rs.id)]}


def held_for_others(db: Session, contact_id: str) -> list[dict]:
    rows = db.execute(select(VaultRecoveryShare).where(VaultRecoveryShare.contact_id == contact_id)).scalars()
    out = []
    for s in rows:
        rs = db.get(VaultRecoverySet, s.set_id)
        if rs is None:
            continue
        out.append({"owner_id": s.owner_id, "display_name": _name(db, s.owner_id), "threshold": rs.threshold,
                    "since": aware(s.created_at).isoformat()})
    return out


def stop_holding(db: Session, contact_id: str, owner_id: str) -> bool:
    """A trusted contact hands the role back. The owner is told, so they can choose someone else."""
    n = 0
    for s in db.execute(select(VaultRecoveryShare).where(VaultRecoveryShare.contact_id == contact_id,
                                                         VaultRecoveryShare.owner_id == owner_id)).scalars():
        db.delete(s)
        n += 1
    db.flush()
    if n:
        notify(db, owner_id, "security.vault_recovery_contact_left", "A trusted contact stepped down",
               "Choose your trusted contacts again in Settings so you can still recover your vault.",
               {"link": SETTINGS_LINK})
    return n > 0


def _name(db: Session, user_id: str) -> str:
    u = db.get(User, user_id)
    return u.display_name if u else ""


# ---------- recovery requests ----------

def _open_requests(db: Session, owner_id: str) -> list[VaultRecoveryRequest]:
    rows = db.execute(select(VaultRecoveryRequest).where(VaultRecoveryRequest.owner_id == owner_id,
                                                         VaultRecoveryRequest.status == "open")).scalars()
    return [r for r in rows if refresh(db, r) == "open"]


def refresh(db: Session, r: VaultRecoveryRequest) -> str:
    """Lazily expire a request after REQUEST_TTL."""
    if r.status == "open" and utcnow() >= aware(r.expires_at):
        _close(db, r, "expired")
    return r.status


def _close(db: Session, r: VaultRecoveryRequest, status: str) -> None:
    """Close and drop the re-wrapped shares: nobody needs them any more, so they are not kept."""
    r.status, r.closed_at = status, utcnow()
    for x in _responses(db, r.id):
        x.envelope = None
    db.flush()


def close_expired(db: Session) -> int:
    """Job: expire requests nobody looked at after REQUEST_TTL, so their shares do not linger."""
    rows = db.execute(select(VaultRecoveryRequest).where(VaultRecoveryRequest.status == "open",
                                                         VaultRecoveryRequest.expires_at <= utcnow()).limit(500)).scalars().all()
    for r in rows:
        _close(db, r, "expired")
    return len(rows)


def _locked(db: Session, request_id: str) -> VaultRecoveryRequest | None:
    return db.execute(select(VaultRecoveryRequest).where(VaultRecoveryRequest.id == request_id).with_for_update()
                      .execution_options(populate_existing=True)).scalar_one_or_none()


def create_request(db: Session, owner_id: str, temp_public_key: str) -> VaultRecoveryRequest:
    if not is_valid_public_key(temp_public_key):
        raise ValueError("temp_public_key must be base64 of a 32-byte X25519 public key")
    lock_member(db, owner_id)
    rs = get_set(db, owner_id)
    if rs is None:
        raise RecoveryConflict("you have no trusted contacts set up")
    if _open_requests(db, owner_id):
        raise RecoveryConflict("you already have an open recovery request")
    now = utcnow()
    recent = db.execute(select(VaultRecoveryRequest).where(VaultRecoveryRequest.owner_id == owner_id)).scalars()
    if sum(1 for r in recent if aware(r.created_at) >= now - timedelta(days=7)) >= MAX_REQUESTS_PER_WEEK:
        raise RateLimited("too many recovery requests this week; try again later")
    r = VaultRecoveryRequest(created_at=now, owner_id=owner_id, set_id=rs.id, threshold=rs.threshold, temp_public_key=temp_public_key,
                             status="open", release_at=now + WAITING_PERIOD, expires_at=now + REQUEST_TTL)
    db.add(r)
    db.flush()
    notify(db, owner_id, "security.vault_recovery_started", "Vault recovery started",
           "Someone signed in to your account asked your trusted contacts for help recovering your vault. "
           "If this was not you, cancel it now in Settings and change your sign-in details. Nothing is released "
           "for 24 hours.", {"request_id": r.id, "link": SETTINGS_LINK})
    name = _name(db, owner_id) or "A connection"
    for s in _shares(db, rs.id):
        if not can_be_contact(db, owner_id, s.contact_id):
            continue
        notify(db, s.contact_id, "vault.recovery_request", f"{name} asks for help recovering their vault",
               "Before you approve, call them or meet in person to confirm it is really them, and compare the "
               "safety code they see.", {"request_id": r.id, "owner_id": owner_id, "link": SETTINGS_LINK})
    return r


def _responses(db: Session, request_id: str) -> list[VaultRecoveryResponse]:
    return list(db.execute(select(VaultRecoveryResponse).where(VaultRecoveryResponse.request_id == request_id)
                           .order_by(VaultRecoveryResponse.created_at)).scalars())


def released(r: VaultRecoveryRequest) -> bool:
    return r.status == "open" and utcnow() >= aware(r.release_at)


def request_dict(db: Session, r: VaultRecoveryRequest) -> dict:
    """Owner's view. Re-wrapped shares appear only after the waiting period, while the request is open."""
    refresh(db, r)
    resp = {x.contact_id: x for x in _responses(db, r.id)}
    contacts = []
    for s in _shares(db, r.set_id):
        x = resp.get(s.contact_id)
        contacts.append({"contact_id": s.contact_id, "display_name": _name(db, s.contact_id),
                         "state": x.decision if x else "pending"})
    approved = [x for x in resp.values() if x.decision == "approved"]
    out = {"id": r.id, "status": r.status, "threshold": r.threshold, "temp_public_key": r.temp_public_key,
           "created_at": aware(r.created_at).isoformat(), "release_at": aware(r.release_at).isoformat(),
           "expires_at": aware(r.expires_at).isoformat(), "approvals": len(approved), "contacts": contacts,
           "released": released(r), "shares": []}
    if released(r):
        out["shares"] = [x.envelope for x in approved]
    return out


def latest_request(db: Session, owner_id: str) -> VaultRecoveryRequest | None:
    return db.execute(select(VaultRecoveryRequest).where(VaultRecoveryRequest.owner_id == owner_id)
                      .order_by(VaultRecoveryRequest.created_at.desc()).limit(1)).scalar_one_or_none()


def own_request(db: Session, owner_id: str, request_id: str) -> VaultRecoveryRequest:
    r = db.get(VaultRecoveryRequest, request_id)
    if r is None or r.owner_id != owner_id:
        raise LookupError("recovery request not found")
    return r


def cancel(db: Session, r: VaultRecoveryRequest) -> None:
    _locked(db, r.id)
    if refresh(db, r) != "open":
        raise RecoveryConflict(f"request is {r.status}")
    _close(db, r, "cancelled")
    for s in _shares(db, r.set_id):
        if not can_be_contact(db, r.owner_id, s.contact_id):
            continue
        notify(db, s.contact_id, "vault.recovery_cancelled", "Recovery request cancelled",
               "The vault recovery request you were asked about was cancelled. No action is needed.",
               {"request_id": r.id, "link": SETTINGS_LINK})


def complete(db: Session, r: VaultRecoveryRequest) -> None:
    _locked(db, r.id)
    if not released(r):
        raise RecoveryConflict("shares are not released yet")
    _close(db, r, "completed")


def _my_share(db: Session, r: VaultRecoveryRequest, contact_id: str) -> VaultRecoveryShare | None:
    return db.execute(select(VaultRecoveryShare).where(VaultRecoveryShare.set_id == r.set_id,
                                                       VaultRecoveryShare.contact_id == contact_id)).scalar_one_or_none()


def incoming(db: Session, contact_id: str) -> list[dict]:
    """Open requests where I hold a share and have not answered yet (blocked pairs are hidden)."""
    rows = db.execute(select(VaultRecoveryShare).where(VaultRecoveryShare.contact_id == contact_id)).scalars()
    out = []
    for s in rows:
        for r in _open_requests(db, s.owner_id):
            if r.set_id != s.set_id or not can_be_contact(db, s.owner_id, contact_id):
                continue
            if any(x.contact_id == contact_id for x in _responses(db, r.id)):
                continue
            out.append({"id": r.id, "owner_id": r.owner_id, "display_name": _name(db, r.owner_id),
                        "created_at": aware(r.created_at).isoformat(), "expires_at": aware(r.expires_at).isoformat(),
                        "temp_public_key": r.temp_public_key, "my_envelope": s.envelope})
    return out


def respond(db: Session, request_id: str, contact_id: str, decision: str, envelope: dict | None) -> VaultRecoveryResponse:
    r = _locked(db, request_id)  # a double tap or two devices: the second answer sees the first
    share = _my_share(db, r, contact_id) if r else None
    if r is None or share is None:
        raise LookupError("recovery request not found")
    if refresh(db, r) != "open":
        raise RecoveryConflict(f"request is {r.status}")
    if not can_be_contact(db, r.owner_id, contact_id):
        raise PermissionError("you cannot respond to this request")
    if any(x.contact_id == contact_id for x in _responses(db, r.id)):
        raise RecoveryConflict("you already answered this request")
    if decision == "approved":
        check_envelope(envelope)
    x = VaultRecoveryResponse(request_id=r.id, contact_id=contact_id, decision=decision,
                              envelope=envelope if decision == "approved" else None)
    db.add(x)
    db.flush()
    who = _name(db, contact_id) or "A trusted contact"
    verb = "approved" if decision == "approved" else "declined"
    notify(db, r.owner_id, f"security.vault_recovery_{verb}", f"{who} {verb} your vault recovery request",
           "Shares are released only after the 24-hour waiting period. If you did not ask, cancel it now.",
           {"request_id": r.id, "link": SETTINGS_LINK})
    return x


# ---------- account data ----------

def export_user_data(db: Session, user_id: str) -> dict:
    b = get_backup(db, user_id)
    rs = get_set(db, user_id)
    reqs = db.execute(select(VaultRecoveryRequest).where(VaultRecoveryRequest.owner_id == user_id)).scalars()
    return {"backup": backup_dict(b) if b else None, "trusted_contacts": set_dict(db, rs) if rs else None,
            "held_for_others": held_for_others(db, user_id),
            "recovery_requests": [{"id": r.id, "status": r.status, "created_at": aware(r.created_at).isoformat()}
                                  for r in reqs]}


def delete_user_data(db: Session, user_id: str) -> None:
    delete_backup(db, user_id, tell=False)
    for r in db.execute(select(VaultRecoveryRequest).where(VaultRecoveryRequest.owner_id == user_id)).scalars():
        db.execute(delete(VaultRecoveryResponse).where(VaultRecoveryResponse.request_id == r.id))
        db.delete(r)
    # Shares this user held for others: drop them (the owner's set then has fewer holders; they are notified).
    for s in db.execute(select(VaultRecoveryShare).where(VaultRecoveryShare.contact_id == user_id)).scalars():
        notify(db, s.owner_id, "security.vault_recovery_contact_left", "A trusted contact left Agora",
               "Choose a new set of trusted contacts in Settings so you can still recover your vault.",
               {"link": SETTINGS_LINK})
        db.delete(s)
    db.execute(delete(VaultRecoveryResponse).where(VaultRecoveryResponse.contact_id == user_id))
    db.flush()
