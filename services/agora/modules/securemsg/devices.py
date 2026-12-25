"""The device key directory: a new key proves itself, waits for a device the member already uses (or the slow recovery
path), and every change lands in the member's key history."""
from __future__ import annotations

import base64
import hashlib
import os
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.ids import utcnow
from agora.core.notify import notify

from . import history, pgpkeys, policy, protocol
from .models import ACTIVE, PENDING, REVOKED, SecuremsgChallenge, SecuremsgDevice, SecuremsgKeyOwner
from .policy import OPENPGP, Rejected

PURPOSES = ("register", "approve", "recover")
CHALLENGE_MINUTES = 10
CONTACTS_PAGE = 50


# ---------------------------------------------------------------- proofs
def new_challenge(db: Session, user_id: str, purpose: str) -> SecuremsgChallenge:
    policy.limit(db, user_id, "challenge", 30, 3600)
    row = SecuremsgChallenge(user_id=user_id, purpose=purpose, nonce=base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("="),
                             expires_at=utcnow() + timedelta(minutes=CHALLENGE_MINUTES))
    db.add(row)
    db.flush()
    return row


def _spend(db: Session, user_id: str, purpose: str, challenge_id: str) -> str:
    row = db.scalar(select(SecuremsgChallenge).where(SecuremsgChallenge.id == challenge_id).with_for_update())
    if row is None or row.user_id != user_id or row.purpose != purpose or _utc(row.expires_at) <= utcnow():
        raise Rejected("bad_challenge", "This step took too long. Start again.")
    nonce = row.nonce
    db.delete(row)
    db.flush()
    return nonce


def statement(purpose: str, *parts: str) -> str:
    return "|".join((f"agora-securemsg/{purpose}/v1", *parts))


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)  # SQLite returns naive times


def bundle_fingerprint(bundle: dict) -> str:
    return hashlib.sha256((bundle["ik_ed25519"] + bundle["ik_mldsa65"]).encode()).hexdigest().upper()


def _signed_by(suite: str, key: Any, proof: Any, text: str) -> bool:
    if suite == OPENPGP:
        return pgpkeys.verify_detached(key, proof, text.encode(), utcnow())
    return (isinstance(proof, dict) and set(proof) == {"ed25519", "mldsa65"}
            and protocol.hybrid_verify(key["ik_ed25519"], key["ik_mldsa65"], text.encode(), proof))


def _device_key(dev: SecuremsgDevice) -> Any:
    """The key a stored device proves things with. A brought-in key that has since ended can no longer vouch."""
    return _checked_pgp(dev.openpgp_key or "") if dev.suite == OPENPGP else dev.bundle


def _checked_pgp(armored: str) -> pgpkeys.CheckedKey:
    if len(armored) > policy.MAX_PGP_KEY:
        raise Rejected("bad_key", "this key is too large; upload a clean copy")
    try:
        return pgpkeys.check_public_key(armored, utcnow())
    except pgpkeys.KeyRefused as exc:
        raise Rejected(exc.code, str(exc)) from exc


def _checked_bundle(bundle: Any) -> dict:
    ok = (isinstance(bundle, dict) and set(bundle) == {"suite", "ik_ed25519", "ik_mldsa65", "prekey"}
          and isinstance(bundle["prekey"], dict) and set(bundle["prekey"]) == {"id", "pk", "sig"}
          and isinstance(bundle["prekey"]["sig"], dict) and set(bundle["prekey"]["sig"]) == {"ed25519", "mldsa65"}
          and protocol.verify_bundle(bundle))
    if not ok:
        raise Rejected("bad_key", "bundle is malformed or its signatures do not verify")
    return bundle


# ---------------------------------------------------------------- lookups
def live_devices(db: Session, user_id: str, states: tuple[str, ...] = (ACTIVE,)) -> list[SecuremsgDevice]:
    return list(db.scalars(select(SecuremsgDevice).where(
        SecuremsgDevice.user_id == user_id, SecuremsgDevice.state.in_(states)).order_by(
        SecuremsgDevice.created_at, SecuremsgDevice.id)))


def own_device(db: Session, user_id: str, device_id: str, active: bool = True) -> SecuremsgDevice:
    dev = db.get(SecuremsgDevice, device_id)
    if dev is None or dev.user_id != user_id or dev.state == REVOKED:
        raise LookupError("device not found")
    if active and dev.state != ACTIVE:
        raise Rejected("device_pending", "This device is waiting for your approval from a device you already use.", 409)
    return dev


# ---------------------------------------------------------------- changes (each holds the member's device lock)
def _lock(db: Session, user_id: str) -> None:
    policy.lock(db, f"devices:{user_id}")
    db.expire_all()  # re-read after waiting for the lock


def _changed(db: Session, user_id: str) -> None:
    db.flush()
    events.publish(db, "securemsg.device_changed", {"user_id": user_id})


def register_device(db: Session, user_id: str, suite: str, bundle: dict | None, openpgp_key: str | None, *,
                    challenge_id: str, proof: Any, name: str = "") -> tuple[SecuremsgDevice, bool]:
    """(device, restored). The first device a member ever has is active at once; later ones wait."""
    if suite not in policy.enabled_suites():
        raise Rejected("suite_off", f"suite {suite[:32]} is not enabled on this server; use {policy.DEFAULT_SUITE}")
    key: Any
    if suite == OPENPGP:
        key = _checked_pgp(openpgp_key or "")
        fpr = key.fingerprint
    else:
        key = _checked_bundle(bundle)
        fpr = bundle_fingerprint(key)
    policy.limit(db, user_id, "register", 10, 86400)
    nonce = _spend(db, user_id, "register", challenge_id)
    if not _signed_by(suite, key, proof, statement("register", user_id, suite, fpr, nonce)):
        raise Rejected("bad_proof", "This device could not prove that it holds the key.")
    _lock(db, user_id)
    policy.lock(db, f"key:{fpr}")
    owner = db.get(SecuremsgKeyOwner, fpr)
    live = live_devices(db, user_id, (ACTIVE, PENDING))
    if owner is not None:
        if owner.user_id != user_id:
            raise Rejected("key_in_use", "This key cannot be used here. Make a new one.")
        same = next((d for d in live if d.fingerprint == fpr), None)
        if same is None or owner.retired:
            raise Rejected("key_removed", "You removed this key before. Make a new one.")
        _store_key(same, suite, key)
        notify(db, user_id, "securemsg.new_device", "Your secure messages key was restored on a device",
               "If this was not you, remove that device in Secure messages and sign out everywhere.", {"device_id": same.id})
        db.flush()
        return same, True
    if len(live) >= policy.MAX_DEVICES:
        raise Rejected("too_many_devices", f"at most {policy.MAX_DEVICES} active devices; revoke one first")
    first = history.head(db, user_id)[0] == 0
    dev = SecuremsgDevice(user_id=user_id, suite=suite, fingerprint=fpr, name=_clean_name(name),
                          state=ACTIVE if first else PENDING, activated_at=utcnow() if first else None)
    _store_key(dev, suite, key)
    db.add_all([dev, SecuremsgKeyOwner(fingerprint=fpr, user_id=user_id, retired=False)])
    db.flush()
    if first:
        history.append(db, dev, "added")
        notify(db, user_id, "securemsg.new_device", "A new device can now read your secure messages",
               "If this was not you, remove it in Secure messages and sign out everywhere.", {"device_id": dev.id})
        _changed(db, user_id)
    else:
        notify(db, user_id, "securemsg.new_device", "A new device wants to read your secure messages",
               "Approve it from a device you already use. If this was not you, remove it and sign out everywhere.",
               {"device_id": dev.id})
    return dev, False


def _store_key(dev: SecuremsgDevice, suite: str, key: Any) -> None:
    if suite == OPENPGP:
        dev.openpgp_key = key.armored
    else:
        dev.bundle = key


def _clean_name(name: str) -> str:
    return " ".join("".join(c if c.isprintable() else " " for c in name).split())[:policy.MAX_DEVICE_NAME]


def rename(db: Session, user_id: str, device_id: str, name: str) -> SecuremsgDevice:
    dev = own_device(db, user_id, device_id, active=False)
    dev.name = _clean_name(name)
    db.flush()
    return dev


def renew_key(db: Session, user_id: str, device_id: str, openpgp_key: str) -> SecuremsgDevice:
    """The same key with a new end date or new encryption parts: only its holder can make one."""
    policy.limit(db, user_id, "renew", 20, 86400)
    dev = own_device(db, user_id, device_id, active=False)
    if dev.suite != OPENPGP:
        raise Rejected("bad_key", "this device does not use an OpenPGP key")
    key = _checked_pgp(openpgp_key)
    if key.fingerprint != dev.fingerprint:
        raise Rejected("bad_key", "that is a different key; add it as a new device instead")
    _store_key(dev, OPENPGP, key)
    db.flush()
    return dev


def rotate_prekey(db: Session, user_id: str, device_id: str, bundle: dict) -> SecuremsgDevice:
    policy.limit(db, user_id, "renew", 20, 86400)
    dev = own_device(db, user_id, device_id, active=False)
    if dev.suite != protocol.SUITE or protocol.SUITE not in policy.enabled_suites():
        raise Rejected("bad_key", "this device does not use that kind of key")
    if bundle_fingerprint(_checked_bundle(bundle)) != dev.fingerprint:
        raise Rejected("bad_key", "identity keys cannot change; register a new device instead")
    dev.bundle = bundle
    db.flush()
    return dev


def approve(db: Session, user_id: str, device_id: str, approver_id: str, challenge_id: str, proof: Any) -> SecuremsgDevice:
    nonce = _spend(db, user_id, "approve", challenge_id)
    _lock(db, user_id)
    dev, by = own_device(db, user_id, device_id, active=False), own_device(db, user_id, approver_id)
    text = statement("approve", user_id, by.id, by.fingerprint, dev.id, dev.fingerprint, nonce)
    if not _signed_by(by.suite, _device_key(by), proof, text):
        raise Rejected("bad_proof", "The approval could not be checked. Try again from a device you already use.")
    if dev.state == ACTIVE:
        return dev
    dev.state, dev.approved_by, dev.activated_at, dev.recovery_ready_at = ACTIVE, by.id, utcnow(), None
    history.append(db, dev, "approved", by, text, proof)
    notify(db, user_id, "securemsg.device_approved", "You approved a device for secure messages",
           "If this was not you, remove it in Secure messages and sign out everywhere.", {"device_id": dev.id})
    _changed(db, user_id)
    return dev


def start_recovery(db: Session, user_id: str, device_id: str, challenge_id: str, proof: Any) -> SecuremsgDevice:
    """For a member who has none of their other devices. It takes effect only after a wait, during which any device
    they still have can refuse it."""
    nonce = _spend(db, user_id, "recover", challenge_id)
    _lock(db, user_id)
    dev = own_device(db, user_id, device_id, active=False)
    if not _signed_by(dev.suite, _device_key(dev), proof, statement("recover", user_id, dev.id, dev.fingerprint, nonce)):
        raise Rejected("bad_proof", "This device could not prove that it holds the key.")
    if dev.state == ACTIVE or dev.recovery_ready_at is not None:
        return dev
    hours = policy.recovery_wait_hours()
    dev.recovery_ready_at = utcnow() + timedelta(hours=hours)
    notify(db, user_id, "securemsg.recovery", "Someone is starting over with your secure messages",
           f"In {hours} hours a new device will replace all your others. If this is not you, remove it now in "
           "Secure messages and sign out everywhere.", {"device_id": dev.id})
    db.flush()
    return dev


def finish_recovery(db: Session, user_id: str, device_id: str) -> SecuremsgDevice:
    _lock(db, user_id)
    dev = own_device(db, user_id, device_id, active=False)
    if dev.state == ACTIVE:
        return dev
    if dev.recovery_ready_at is None or _utc(dev.recovery_ready_at) > utcnow():
        raise Rejected("recovery_wait", "This device cannot take over yet.", 409,
                       ready_at=_utc(dev.recovery_ready_at).isoformat() if dev.recovery_ready_at else None)
    for other in live_devices(db, user_id, (ACTIVE, PENDING)):
        if other.id != dev.id:
            _retire(db, other)
    dev.state, dev.activated_at, dev.recovery_ready_at = ACTIVE, utcnow(), None
    history.append(db, dev, "reset")
    notify(db, user_id, "securemsg.new_device", "A new device replaced all your others for secure messages",
           "People you write to will be told that your keys changed.", {"device_id": dev.id})
    _changed(db, user_id)
    return dev


def revoke_device(db: Session, user_id: str, device_id: str) -> None:
    _lock(db, user_id)
    _retire(db, own_device(db, user_id, device_id, active=False))
    _changed(db, user_id)


def _retire(db: Session, dev: SecuremsgDevice) -> None:
    """Mail waiting for the device goes. Mail it sent stays readable: the row keeps its public key while any is queued."""
    from . import mailbox

    was_active = dev.state == ACTIVE
    dev.state, dev.revoked_at, dev.recovery_ready_at = REVOKED, utcnow(), None
    owner = db.get(SecuremsgKeyOwner, dev.fingerprint)
    if owner is not None:
        owner.retired = True
    db.flush()
    mailbox.drop_deliveries(db, recipient_device_id=dev.id)
    if was_active:
        history.append(db, dev, "removed")


# ---------------------------------------------------------------- views
def _iso(value: datetime | None) -> str | None:
    return _utc(value).isoformat() if value else None


def own_view(dev: SecuremsgDevice, restored: bool = False) -> dict[str, Any]:
    return {"device_id": dev.id, "suite": dev.suite, "bundle": dev.bundle, "openpgp_key": dev.openpgp_key,
            "fingerprint": dev.fingerprint, "state": dev.state, "name": dev.name, "created_at": _iso(dev.created_at),
            "last_used": dev.last_used.isoformat() if dev.last_used else None, "approved_by_device_id": dev.approved_by,
            "recovery_ready_at": _iso(dev.recovery_ready_at), "restored": restored}


def public_view(dev: SecuremsgDevice) -> dict[str, Any]:
    return {"device_id": dev.id, "suite": dev.suite, "bundle": dev.bundle, "openpgp_key": dev.openpgp_key,
            "fingerprint": dev.fingerprint, "added_at": _iso(dev.activated_at)}


def bundles_for(db: Session, viewer: str, user_ids: list[str], conv: str | None = None) -> dict[str, Any]:
    """People the viewer may not contact are left out silently, so this is not a membership oracle."""
    allowed = [u for u in dict.fromkeys(user_ids) if policy.may_message(db, viewer, u, conv)]
    names, users, info = policy.names(db, allowed), {}, {}
    for uid in allowed:
        if uid not in names:
            continue
        seq, head = history.head(db, uid)
        info[uid] = {"display_name": names[uid], "history_seq": seq, "history_head": head}
        if devs := live_devices(db, uid):
            users[uid] = [public_view(d) for d in devs]
    return {"users": users, "info": info}


def history_for(db: Session, viewer: str, user_id: str, conv: str | None, after_seq: int) -> list[dict[str, Any]]:
    return history.entries(db, user_id, after_seq) if policy.may_message(db, viewer, user_id, conv) else []


def contacts(db: Session, user_id: str, query: str = "") -> dict[str, Any]:
    """People the member may start a conversation with: connections and members of their (not self-join) groups,
    by name. `more` says that a search would narrow it down."""
    from agora.core import groups

    ids: set[str] = set()
    try:
        from agora.modules.requests import api as requests_api

        ids.update(requests_api.connections_of(db, user_id))
    except ImportError:
        pass
    for g in groups.groups_of(db, user_id):
        ids.update(groups.member_ids(db, g.id, humans_only=True))
    ids.discard(user_id)
    mod = policy.moderation()
    ids = mod.reachable_ids(db, ids) - mod.blocked_ids(db, user_id) if mod is not None else set()
    wanted, names = query.strip().casefold(), policy.names(db, ids)
    matches = sorted((n.casefold(), u) for u, n in names.items() if u in ids and wanted in n.casefold())
    found: list[str] = []
    for _, uid in matches:
        if len(found) > CONTACTS_PAGE:
            break
        if policy.may_contact(db, user_id, uid):
            found.append(uid)
    shown = found[:CONTACTS_PAGE]
    ready = set(db.scalars(select(SecuremsgDevice.user_id).where(
        SecuremsgDevice.user_id.in_(shown), SecuremsgDevice.state == ACTIVE))) if shown else set()
    return {"people": [{"user_id": u, "display_name": names[u], "has_device": u in ready} for u in shown],
            "more": len(found) > CONTACTS_PAGE}
