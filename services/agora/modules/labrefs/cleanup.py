"""The hourly job: pass on what is due, look at evidence again, publish the weekly yes/no, forget old conversations.
Does nothing while the feature is off."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.jobs import each_item

from . import pool, service
from .asking import THREAD_DAYS, tell
from .models import Inquiry, Invite, Message, Thread

KEEP_THREAD = timedelta(days=30)  # after it ended
KEEP_REPORTED = timedelta(days=180)
KEEP_INQUIRY = timedelta(days=90)  # also what "you can ask again after 90 days" looks at


def _reaches(db: Session, t: Thread) -> bool:
    from agora.modules.moderation import api as mod

    return bool(t.member_id) and not pool.barred_ids(db, [t.candidate_id, t.member_id]) and mod.may_reach(db, t.candidate_id, t.member_id)


def release_due(db: Session, now: datetime, limit: int = 500) -> int:
    """A held-back item whose people may no longer reach each other just stays held back; nobody is told."""
    n = 0
    waiting = or_(Thread.released.is_(False) & (Thread.release_at <= now),
                  Thread.answers_released.is_(False) & (Thread.answers_release_at <= now),
                  Thread.id.in_(select(Message.thread_id).where(Message.released.is_(False), Message.release_at <= now)))
    ids = db.execute(select(Thread.id).where(Thread.status == "open", Thread.expires_at > now, waiting).order_by(Thread.id).limit(limit)).scalars()
    for tid in ids.all():
        with each_item(db, "labrefs release"):
            t = db.get(Thread, tid, with_for_update=True, populate_existing=True)
            if t is None or t.status != "open" or not _reaches(db, t):
                continue
            changed = False
            if not t.released and t.release_at is not None and service.aware(t.release_at) <= now:
                t.released, t.expires_at, changed = True, now + timedelta(days=THREAD_DAYS), True
            if t.released and t.answers and not t.answers_released and t.answers_release_at and service.aware(t.answers_release_at) <= now:
                t.answers_released = changed = True
            for m in db.execute(select(Message).where(Message.thread_id == tid, Message.author_pid == t.member_pid,
                                                      Message.released.is_(False), Message.release_at <= now)).scalars():
                m.released = changed = True
            if changed:
                tell(db, t.candidate_id)
                n += 1
    return n


def purge(db: Session, now: datetime, limit: int = 500) -> int:
    old = or_(Thread.expires_at < now - KEEP_THREAD, (Thread.status == "closed") & (Thread.updated_at < now - KEEP_THREAD))
    keep = Thread.reported_at.is_(None) | (Thread.reported_at < now - KEEP_REPORTED)
    ids = list(db.execute(select(Thread.id).where(old, keep).order_by(Thread.id).limit(limit)).scalars())
    db.execute(delete(Message).where(Message.thread_id.in_(ids)))
    db.execute(delete(Thread).where(Thread.id.in_(ids)))
    done = list(db.execute(select(Inquiry.id).where(Inquiry.created_at < now - KEEP_INQUIRY, Inquiry.id.not_in(select(Thread.inquiry_id)))
                           .order_by(Inquiry.id).limit(limit)).scalars())
    db.execute(delete(Invite).where(Invite.inquiry_id.in_(done)))
    db.execute(delete(Inquiry).where(Inquiry.id.in_(done)))
    db.flush()
    return len(ids) + len(done)


def tick(db: Session, now: datetime | None = None) -> dict[str, Any]:
    if not service.flag_enabled():
        return {"skipped": "off"}
    now = now or utcnow()
    return {"passed_on": release_due(db, now), "checked": service.recheck_evidence(db), "published": service.publish_pools(db),
            "forgotten": purge(db, now)}
