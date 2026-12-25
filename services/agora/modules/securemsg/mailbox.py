"""The sealed mailbox: opaque ciphertext waits for each recipient device until it is acknowledged or expires."""
from __future__ import annotations

import base64
import binascii
import re
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.core.notify import notify

from . import devices, pgp, pgpkeys, policy, protocol
from .models import (
    ACTIVE,
    SecuremsgDelivery,
    SecuremsgDevice,
    SecuremsgMessage,
)
from .policy import OPENPGP, Rejected

HEADER_V = {OPENPGP: 2, protocol.SUITE: 1}
_CONV = re.compile(r"[A-Za-z0-9_-]{8,64}")
_MSG = re.compile(r"[A-Za-z0-9_-]{8,64}={0,2}")
QUIET_MINUTES = 10  # one "new secure message" notice covers what arrives in the next minutes


# ---------------------------------------------------------------- what may be sent
def _b64(value: Any, low: int, high: int) -> bool:
    if not isinstance(value, str) or len(value) > high * 4 // 3 + 4:
        return False
    try:
        return low <= len(base64.b64decode(value, validate=True)) <= high
    except (binascii.Error, ValueError):
        return False


def _check_wrapped(w: object) -> None:
    ok = (isinstance(w, dict) and set(w) == {"prekey", "kem_ct", "nonce", "ct"} and isinstance(w["prekey"], str)
          and 1 <= len(w["prekey"]) <= 64 and _b64(w["kem_ct"], protocol.XWING_CT, protocol.XWING_CT)
          and _b64(w["nonce"], 12, 12) and _b64(w["ct"], 48, 48))
    if not ok:
        raise Rejected("bad_message", "wrapped_key must have exactly prekey, kem_ct, nonce, ct")


def _check_content(mode: str, header: dict, nonce: str, ciphertext: str, n_deliveries: int) -> None:
    if mode not in policy.enabled_suites():
        raise Rejected("suite_off", "unknown or disabled mode")
    if set(header) != {"v", "suite", "conv", "msg"} or header["suite"] != mode:
        raise Rejected("bad_message", "header must be exactly {v, suite, conv, msg} with suite equal to mode")
    if type(header["v"]) is not int or header["v"] != HEADER_V[mode]:
        raise Rejected("bad_message", f"header v must be {HEADER_V[mode]} for this mode")
    if not (isinstance(header["conv"], str) and _CONV.fullmatch(header["conv"])
            and isinstance(header["msg"], str) and _MSG.fullmatch(header["msg"])):
        raise Rejected("bad_message", "bad conv or msg id")
    if len(ciphertext) > policy.MAX_CIPHERTEXT or not 1 <= n_deliveries <= policy.MAX_DELIVERIES:
        raise Rejected("bad_message", "message too large or bad recipient count")
    if mode == OPENPGP:
        if nonce:
            raise Rejected("bad_message", "nonce must be empty in this mode")
        try:
            pgpkeys.check_message(ciphertext, policy.MAX_DELIVERIES + policy.MAX_DEVICES)
        except pgp.PgpError as exc:
            raise Rejected("bad_message", f"openpgp ciphertext refused: {exc}") from exc
    elif not _b64(nonce, 12, 12) or not _b64(ciphertext, 1, protocol.PAD_BUCKETS[-1] + 16) \
            or len(base64.b64decode(ciphertext)) - 16 not in protocol.PAD_BUCKETS:
        raise Rejected("bad_message", "ciphertext must be one padded AES-256-GCM message")


def _recipients(db: Session, sender: str, mode: str, conv: str, sender_device_id: str, deliveries: list[dict]
                ) -> list[tuple[SecuremsgDevice, dict | None]]:
    """The recipient devices, all allowed; "exists but not allowed" and "unknown" get the same answer."""
    rows: list[tuple[SecuremsgDevice, dict | None]] = []
    refused: list[str] = []
    seen: set[str] = {sender_device_id}
    ok_user: dict[str, bool] = {}
    ids = [str(d.get("device_id", "")) for d in deliveries]
    # Locked in id order, so a device removed at the same moment cannot be left with mail behind it.
    found = {d.id: d for d in db.scalars(select(SecuremsgDevice).where(SecuremsgDevice.id.in_(ids)).order_by(
        SecuremsgDevice.id).with_for_update(read=True))}
    for d, did in zip(deliveries, ids, strict=True):
        dev = found.get(did)
        if dev is not None and dev.state == ACTIVE and did not in seen and dev.user_id not in ok_user:
            ok_user[dev.user_id] = policy.may_message(db, sender, dev.user_id, conv)
        if dev is None or dev.state != ACTIVE or did in seen or not ok_user.get(dev.user_id):
            refused.append(did)
            continue
        if dev.suite != mode:
            raise Rejected("bad_message", "recipient device uses another suite")
        if mode == protocol.SUITE:
            _check_wrapped(d.get("wrapped_key"))
        elif d.get("wrapped_key") is not None:
            raise Rejected("bad_message", "wrapped_key is not used in this mode")
        seen.add(did)
        rows.append((dev, d.get("wrapped_key")))
    if refused:
        raise Rejected("unknown_device", "unknown recipient device", device_ids=refused)
    others = {dev.user_id for dev, _ in rows} - {sender}
    if len(others) > 1 and not policy.is_group(db, conv):
        raise Rejected("group_needed", "Start a group to write to more than one person at once.")
    return rows


def _has_room(db: Session, device_id: str, sender: str, size: int, now: datetime) -> bool:
    items, used, mine, my_bytes = db.execute(select(
        func.count(), func.coalesce(func.sum(SecuremsgMessage.size), 0),
        func.count().filter(SecuremsgMessage.sender_user_id == sender),
        func.coalesce(func.sum(SecuremsgMessage.size).filter(SecuremsgMessage.sender_user_id == sender), 0),
    ).select_from(SecuremsgDelivery).join(SecuremsgMessage, SecuremsgMessage.id == SecuremsgDelivery.message_id).where(
        SecuremsgDelivery.recipient_device_id == device_id, SecuremsgDelivery.expires_at > now)).one()
    return (items < policy.DEVICE_ITEMS and used + size <= policy.DEVICE_BYTES
            and mine < policy.SENDER_ITEMS and my_bytes + size <= policy.SENDER_BYTES)


def send(db: Session, sender: str, mode: str, header: dict, nonce: str, ciphertext: str, deliveries: list[dict],
         expires_in_seconds: int | None = None, *, sender_device_id: str) -> dict[str, Any]:
    _check_content(mode, header, nonce, ciphertext, len(deliveries))
    policy.limit(db, sender, "send", 3000, 86400)
    try:
        mine = devices.own_device(db, sender, sender_device_id)
    except LookupError as exc:
        raise Rejected("unknown_device", "This device was removed from your secure messages.", device_ids=[sender_device_id]) from exc
    if mine.suite != mode:
        raise Rejected("bad_message", "this device uses another suite")
    conv, msg_id = header["conv"], header["msg"]
    policy.lock(db, f"msg:{sender}:{msg_id}")
    earlier = db.scalar(select(SecuremsgMessage).where(
        SecuremsgMessage.sender_user_id == sender, SecuremsgMessage.msg_id == msg_id))
    if earlier is not None:
        if (earlier.ciphertext, earlier.header) != (ciphertext, header):
            raise Rejected("message_id_used", "This message id was already used.", 409)
        return _receipt(earlier, [], duplicate=True)
    rows = _recipients(db, sender, mode, conv, mine.id, deliveries)
    now = utcnow()
    longest = policy.retention_days() * 86400
    ttl = longest if expires_in_seconds is None else max(60, min(longest, int(expires_in_seconds)))
    size = len(ciphertext)
    room, skipped = [], []
    for dev, wrapped in rows:
        if _has_room(db, dev.id, sender, size, now):
            room.append((dev, wrapped))
        else:
            skipped.append({"device_id": dev.id, "reason": "mailbox_full"})
    others = {dev.user_id for dev, _ in rows} - {sender}
    if not room or (others and not others & {dev.user_id for dev, _ in room}):
        raise Rejected("mailbox_full", "Their mailbox is full. They need to open Secure messages before you can send more.", 409)
    msg = SecuremsgMessage(conv_id=conv, msg_id=msg_id, sender_user_id=sender, sender_device_id=mine.id, mode=mode,
                           header=header, nonce=nonce, ciphertext=ciphertext, size=size,
                           expires_at=now + timedelta(seconds=ttl))
    db.add(msg)
    db.flush()
    quiet = _recently_told(db, others, now, msg.id)
    db.add_all([SecuremsgDelivery(message_id=msg.id, recipient_user_id=dev.user_id, recipient_device_id=dev.id,
                                  wrapped_key=w, expires_at=msg.expires_at) for dev, w in room])
    db.flush()
    mod = policy.moderation()
    for uid in sorted({dev.user_id for dev, _ in room} - {sender} - quiet):  # content-free: no sender, no preview
        if mod is None or sender not in mod.muted_ids(db, uid):
            notify(db, uid, "securemsg.new", "New secure message", "", {})
    return _receipt(msg, skipped)


def _recently_told(db: Session, users: set[str], now: datetime, new_id: str) -> set[str]:
    """People who already have unread mail from the last few minutes, so were told a moment ago."""
    return set(db.scalars(select(SecuremsgDelivery.recipient_user_id).join(
        SecuremsgMessage, SecuremsgMessage.id == SecuremsgDelivery.message_id).where(
        SecuremsgDelivery.recipient_user_id.in_(users), SecuremsgMessage.id != new_id,
        SecuremsgMessage.sender_user_id != SecuremsgDelivery.recipient_user_id,
        SecuremsgMessage.created_at > now - timedelta(minutes=QUIET_MINUTES)))) if users else set()


def _receipt(msg: SecuremsgMessage, skipped: list[dict], duplicate: bool = False) -> dict[str, Any]:
    return {"id": msg.id, "expires_at": devices._iso(msg.expires_at), "duplicate": duplicate, "skipped": skipped}


# ---------------------------------------------------------------- picking up
def _cursor(at: datetime, delivery_id: str) -> str:
    return base64.urlsafe_b64encode(f"{at.isoformat()}~{delivery_id}".encode()).decode()


def _read_cursor(value: str) -> tuple[datetime, str]:
    try:
        at, _, did = base64.b64decode(value, altchars=b"-_", validate=True).decode().partition("~")
        return datetime.fromisoformat(at), did
    except (ValueError, binascii.Error) as exc:
        raise Rejected("bad_message", "bad page marker; start again from the first page") from exc


def inbox(db: Session, user_id: str, device_id: str, limit: int = policy.PAGE_ITEMS, after: str | None = None) -> dict[str, Any]:
    me = devices.own_device(db, user_id, device_id)
    now = utcnow()
    if me.last_used != now.date():
        me.last_used = now.date()
    mine = and_(SecuremsgDelivery.recipient_device_id == device_id, SecuremsgDelivery.recipient_user_id == user_id,
                SecuremsgDelivery.expires_at > now)
    senders = set(db.scalars(select(SecuremsgMessage.sender_user_id).join(
        SecuremsgDelivery, SecuremsgDelivery.message_id == SecuremsgMessage.id).where(mine).distinct()))
    held = {s for s in senders if not policy.reachable(db, user_id, s)}
    mod = policy.moderation()
    for s in held & (mod.blocked_ids(db, user_id) if mod is not None else set()):
        drop_between(db, user_id, s)
    where = [mine] + ([SecuremsgMessage.sender_user_id.notin_(held)] if held else [])
    if after is not None:
        at, did = _read_cursor(after)
        where.append(or_(SecuremsgMessage.created_at > at, and_(SecuremsgMessage.created_at == at, SecuremsgDelivery.id > did)))
    order = (SecuremsgMessage.created_at, SecuremsgDelivery.id)
    want = max(1, min(limit, policy.PAGE_ITEMS))
    # Sizes first, so a page never loads more ciphertext than it returns.
    listed = db.execute(select(SecuremsgDelivery.id, SecuremsgMessage.created_at, SecuremsgMessage.size).join(
        SecuremsgMessage, SecuremsgMessage.id == SecuremsgDelivery.message_id).where(*where).order_by(*order).limit(want + 1)).all()
    page, total = [], 0
    for row in listed[:want]:
        if page and total + row.size > policy.PAGE_BYTES:
            break
        page.append(row)
        total += row.size
    rows = db.execute(select(SecuremsgDelivery, SecuremsgMessage, SecuremsgDevice).join(
        SecuremsgMessage, SecuremsgMessage.id == SecuremsgDelivery.message_id).outerjoin(
        SecuremsgDevice, SecuremsgDevice.id == SecuremsgMessage.sender_device_id).where(
        SecuremsgDelivery.id.in_([r.id for r in page])).order_by(*order)).all() if page else []
    more = len(page) < len(listed)
    names = policy.names(db, {m.sender_user_id for _, m, _ in rows})
    return {"items": [_item(d, m, dev) for d, m, dev in rows],
            "next": _cursor(page[-1].created_at, page[-1].id) if more else None,
            "people": {uid: {"display_name": n} for uid, n in names.items()}}


def _item(d: SecuremsgDelivery, m: SecuremsgMessage, dev: SecuremsgDevice | None) -> dict[str, Any]:
    sender = {"device_id": dev.id, "suite": dev.suite, "fingerprint": dev.fingerprint, "openpgp_key": dev.openpgp_key,
              "bundle": dev.bundle, "revoked_at": devices._iso(dev.revoked_at)} if dev is not None else None
    return {"delivery_id": d.id, "sender_user_id": m.sender_user_id, "mode": m.mode, "header": m.header, "nonce": m.nonce,
            "ciphertext": m.ciphertext, "wrapped_key": d.wrapped_key, "accepted_at": devices._iso(m.created_at),
            "expires_at": devices._iso(d.expires_at), "sender_device": sender}


def ack(db: Session, user_id: str, device_id: str, delivery_ids: list[str]) -> int:
    """Delete delivered items. A message row goes when its last delivery is gone."""
    devices.own_device(db, user_id, device_id)
    return drop_deliveries(db, SecuremsgDelivery.id.in_(delivery_ids[:500]), SecuremsgDelivery.recipient_user_id == user_id,
                           recipient_device_id=device_id)


# ---------------------------------------------------------------- deleting
def drop_deliveries(db: Session, *where: Any, recipient_device_id: str | None = None) -> int:
    """Delete matching deliveries and every message left without one. The message rows are locked first, in id order,
    so two devices acknowledging the last two copies at once cannot leave the message behind."""
    if recipient_device_id is not None:
        where = (*where, SecuremsgDelivery.recipient_device_id == recipient_device_id)
    ids = sorted(set(db.scalars(select(SecuremsgDelivery.message_id).where(*where))))
    gone = 0
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        db.scalars(select(SecuremsgMessage.id).where(SecuremsgMessage.id.in_(part)).order_by(
            SecuremsgMessage.id).with_for_update()).all()
        gone += db.execute(delete(SecuremsgDelivery).where(SecuremsgDelivery.message_id.in_(part), *where).execution_options(
            synchronize_session=False)).rowcount or 0
        left = select(SecuremsgDelivery.message_id).where(SecuremsgDelivery.message_id.in_(part))
        db.execute(delete(SecuremsgMessage).where(SecuremsgMessage.id.in_(part), SecuremsgMessage.id.notin_(left)).execution_options(
            synchronize_session=False))
    db.flush()
    return gone


def drop_sent_by(db: Session, sender: str) -> None:
    sent = select(SecuremsgMessage.id).where(SecuremsgMessage.sender_user_id == sender)
    drop_deliveries(db, SecuremsgDelivery.message_id.in_(sent))
    db.execute(delete(SecuremsgMessage).where(SecuremsgMessage.sender_user_id == sender).execution_options(synchronize_session=False))
    db.flush()


def drop_between(db: Session, a: str, b: str) -> None:
    """One blocked the other: whatever still waits between the two goes, in both directions."""
    for sender, recipient in ((a, b), (b, a)):
        sent = select(SecuremsgMessage.id).where(SecuremsgMessage.sender_user_id == sender)
        drop_deliveries(db, SecuremsgDelivery.recipient_user_id == recipient, SecuremsgDelivery.message_id.in_(sent))
