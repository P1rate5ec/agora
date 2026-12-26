"""The push outbox: what is due is checked once more, folded when it is a lot, and sent.

Quiet by design:
- more than `FOLD_OVER` pushes waiting for one member (the end of quiet hours, a busy minute, a worker that was away) go
  out as one: "12 new notifications on Agora", which opens the list;
- after `FOLD_OVER` pushes within `CALM` the next ones wait until it has passed, and are folded then;
- a push whose notification the member has read in the meantime, or that is only useful for a while
  (`SHORT_LIVED`), is not sent at all.
Security notices, the member's own test and calls for help right now (`data.priority == "high"`) go out on their own."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from . import claim, mail, providers, sendcheck
from .models import NotificationItem, PushDevice, PushOutbox
from .pushprivacy import PRIVATE_KIND, outside_kind

log = logging.getLogger("agora.notifications")
MAX_ATTEMPTS = 6
BACKOFF_BASE_SECONDS = 30
FOLD_OVER = 6
CALM = timedelta(minutes=15)
# Kinds that mean nothing any more after a while (a kind or the start of one).
SHORT_LIVED = {"overmyshoulder.ping": timedelta(minutes=30), "overmyshoulder.matched": timedelta(minutes=30),
               "club_session_reminder": timedelta(hours=1)}


def devices_of(db: Session, user_id: str) -> list[PushDevice]:
    return list(db.execute(select(PushDevice).where(PushDevice.user_id == user_id)
                           .order_by(PushDevice.created_at)).scalars())


def to_push_message(message: dict, key: str = "") -> providers.PushMessage:
    data = {"kind": outside_kind(str(message.get("kind") or ""))}
    if message.get("item_id"):
        data["item_id"] = str(message["item_id"])
    return providers.PushMessage(title=message.get("title", ""), body=message.get("body", ""), data=data,
                                 collapse_id=key)


def process_outbox(db: Session, now: datetime | None = None, limit: int = 200,
                   user_id: str | None = None, durable: bool = False) -> dict[str, int]:
    """Send due pushes (`durable`: the worker job, which commits per row). Each row is claimed first (claim.py: one sender per row, lease for crashed senders);
    retries transient failures with exponential backoff; prunes dead tokens."""
    now = now or utcnow()
    stats = {"sent": 0, "retry": 0, "failed": 0, "no_devices": 0, "pruned": 0}
    where = [PushOutbox.user_id == user_id] if user_id else []
    _calm_down(db, now, user_id)
    claim.commit_point(db, durable)
    clock = claim.pass_clock(now)
    for row_id in claim.due_ids(db, PushOutbox, now, limit, *where):
        _send_one(db, row_id, clock(), stats, durable)  # each row's lease runs from its own claim time
    db.flush()
    return stats


def _drop_reason(db: Session, row: PushOutbox, now: datetime) -> str | None:
    """Why this push must not go out any more (sendcheck.drop_reason, read already, too late), or None."""
    message = row.message or {}
    kind, actor = str(message.get("kind") or ""), message.get("actor_id")
    if reason := sendcheck.drop_reason(db, row.user_id, kind, str(actor) if actor else None):
        return reason
    if message.get("alone") and kind not in SHORT_LIVED:
        return None
    created = mail.aware(row.created_at)
    if kind in SHORT_LIVED and created is not None and created < now - SHORT_LIVED[kind]:
        return "too_late"
    item = db.get(NotificationItem, row.item_id, populate_existing=True) if row.item_id else None
    return "read" if item is not None and item.read_at is not None else None


def _calm_down(db: Session, now: datetime, user_id: str | None) -> None:
    """Folds and delays (module docstring), before anything is claimed. Works on rows nobody has claimed; a row another
    sender takes meanwhile is simply left to it."""
    where = [PushOutbox.user_id == user_id] if user_id else []
    ready = [PushOutbox.status == "pending", PushOutbox.next_attempt_at <= now, PushOutbox.attempts == 0, *where]
    recent = dict(db.execute(select(PushOutbox.user_id, func.count()).where(
        PushOutbox.status == "sent", PushOutbox.updated_at > now - CALM,
        PushOutbox.user_id.in_(select(PushOutbox.user_id).where(*ready).distinct())).group_by(PushOutbox.user_id)).all())
    many = dict(db.execute(select(PushOutbox.user_id, func.count()).where(*ready)
                           .group_by(PushOutbox.user_id).having(func.count() > FOLD_OVER)).all())
    for uid in {u for u, n in recent.items() if n >= FOLD_OVER} | set(many):
        rows = [r for r in db.scalars(select(PushOutbox).where(PushOutbox.user_id == uid, *ready)
                                      .order_by(PushOutbox.created_at, PushOutbox.id))
                if not (r.message or {}).get("alone") and not mail.is_security(str((r.message or {}).get("kind") or ""))]
        if recent.get(uid, 0) >= FOLD_OVER:
            _set(db, rows, next_attempt_at=now + CALM)
        elif len(rows) > FOLD_OVER:
            _fold(db, [r for r in rows if _drop_reason(db, r, now) is None])


def _set(db: Session, rows: list[PushOutbox], **values: object) -> int:
    done = 0
    for part in range(0, len(rows), 500):
        ids = [r.id for r in rows[part:part + 500]]
        done += db.execute(update(PushOutbox).where(PushOutbox.id.in_(ids), PushOutbox.status == "pending")
                           .values(**values).execution_options(synchronize_session=False)).rowcount or 0
    for r in rows:
        db.expire(r)
    return done


def _fold(db: Session, rows: list[PushOutbox]) -> None:
    """Makes one push of these: the oldest row carries the number, the others are done ("merged")."""
    if len(rows) <= FOLD_OVER:
        return
    lead, rest = rows[0], rows[1:]
    lead_id = lead.id
    count = _set(db, rest, status="merged") + sum(int((r.message or {}).get("count") or 0) for r in rows) + 1
    db.execute(update(PushOutbox).where(PushOutbox.id == lead_id, PushOutbox.status == "pending").values(
        item_id=None, message={"title": f"{count} new notifications on Agora", "kind": PRIVATE_KIND, "item_id": None,
                               "count": count}).execution_options(synchronize_session=False))
    db.expire(lead)


def _send_one(db: Session, row_id: str, now: datetime, stats: dict[str, int], durable: bool) -> None:
    row = claim.claim(db, PushOutbox, row_id, now)
    if row is None:  # another sender has it, or it is no longer due
        return
    token = row.claimed_by
    if row.attempts > MAX_ATTEMPTS:  # claimed again after senders kept dying mid-send: give up
        claim.finish(db, PushOutbox, row, token, status="failed", last_error="sender lease expired")
        stats["failed"] += 1
        claim.commit_point(db, durable)
        return
    if not mail.is_security(str((row.message or {}).get("kind") or "")) and mail.paused_recipient(db, row.user_id):
        claim.finish(db, PushOutbox, row, token, status="skipped")  # queued before the account was paused
        stats["skipped"] = stats.get("skipped", 0) + 1
        claim.commit_point(db, durable)
        return
    if reason := _drop_reason(db, row, now):
        # Queued before its module was switched off, before the recipient or the actor became unreachable, before a
        # block was made or before it was read: dropped for good, never sent or retried.
        claim.finish(db, PushOutbox, row, token, status="dropped", last_error=reason, remaining=[])
        stats["dropped"] = stats.get("dropped", 0) + 1
        claim.commit_point(db, durable)
        return
    claim.commit_point(db, durable)  # the claim is durable before any provider call
    devs = {d.id: d for d in devices_of(db, row.user_id)}
    todo = [d for d in (row.remaining if row.remaining is not None else list(devs)) if d in devs]
    if not todo:
        status = "no_devices" if row.remaining is None else "sent"
        if claim.finish(db, PushOutbox, row, token, status=status):
            stats[status] += 1
        claim.commit_point(db, durable)
        return
    msg = to_push_message(row.message, key=row.id)
    left: list[str] = []
    last_error = row.last_error
    for dev_id in todo:
        dev = devs[dev_id]
        res = providers.provider_for(dev.platform).send(dev.token, msg)
        if res.status == providers.OK:
            continue
        if res.status == providers.UNREGISTERED:
            db.delete(dev)
            stats["pruned"] += 1
        else:
            last_error = res.detail[:300]
            if res.status == providers.TRANSIENT:
                left.append(dev_id)
    values: dict = {"remaining": left, "last_error": last_error}
    if not left:
        values["status"], outcome = "sent", "sent"
    elif row.attempts >= MAX_ATTEMPTS:
        values["status"], outcome = "failed", "failed"
    else:
        values.update(status="pending", next_attempt_at=now + timedelta(seconds=BACKOFF_BASE_SECONDS * 2 ** (row.attempts - 1)))
        outcome = "retry"
    if claim.finish(db, PushOutbox, row, token, **values):
        stats[outcome] += 1
    else:
        log.warning("push outbox row lost its claim before finishing; the new owner decides")
    claim.commit_point(db, durable)
