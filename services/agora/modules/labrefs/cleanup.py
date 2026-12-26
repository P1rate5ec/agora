"""The hourly job: pass on what is due, look at evidence again, publish the weekly yes/no, forget old conversations.
While the feature is off it only erases: what members took back, and old conversations.
Readers do not depend on it: conversations.py applies both rules itself."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.jobs import each_item

from . import pool, service
from .asking import THREAD_DAYS, tell
from .conversations import finish_leaving, forgotten
from .models import Inquiry, Invite, Message, Thread

KEEP_INQUIRY = timedelta(days=90)  # also what "you can ask again after 90 days" looks at


def release_due(db: Session, now: datetime, limit: int = 500) -> int:
    """An item between accounts that may no longer talk (a ban, never a block) just stays held back; nobody is told."""
    n = 0
    waiting = or_(Thread.released.is_(False) & (Thread.release_at <= now),
                  Thread.answers_released.is_(False) & (Thread.answers_release_at <= now),
                  Thread.id.in_(select(Message.thread_id).where(Message.released.is_(False), Message.release_at <= now)))
    ids = db.execute(select(Thread.id).where(
        Thread.status == "open", Thread.closing_at.is_(None), Thread.expires_at > now, waiting).order_by(Thread.id).limit(limit)).scalars()
    for tid in ids.all():
        with each_item(db, "labrefs release"):
            t = db.get(Thread, tid, with_for_update=True, populate_existing=True)
            if t is None or t.status != "open" or t.closing_at or not pool.may_continue(db, t.candidate_id, t.member_id):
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


def finish_closing(db: Session, now: datetime, limit: int = 500) -> int:
    """Conversations the member left a while ago: now the asker sees it too."""
    n = 0
    for tid in db.execute(select(Thread.id).where(Thread.closing_at <= now).order_by(Thread.id).limit(limit)).scalars().all():
        with each_item(db, "labrefs closing"):
            t = db.get(Thread, tid, with_for_update=True, populate_existing=True)
            if t is not None and t.closing_at is not None:
                finish_leaving(db, t)
                n += 1
    return n


def purge(db: Session, now: datetime, limit: int = 500) -> int:
    ids = list(db.execute(select(Thread.id).where(forgotten(now)).order_by(Thread.id).limit(limit)).scalars())
    db.execute(delete(Message).where(Message.thread_id.in_(ids)))
    db.execute(delete(Thread).where(Thread.id.in_(ids)))
    done = list(db.execute(select(Inquiry.id).where(Inquiry.created_at < now - KEEP_INQUIRY, Inquiry.id.not_in(select(Thread.inquiry_id)))
                           .order_by(Inquiry.id).limit(limit)).scalars())
    db.execute(delete(Invite).where(Invite.inquiry_id.in_(done)))
    db.execute(delete(Inquiry).where(Inquiry.id.in_(done)))
    db.flush()
    return len(ids) + len(done)


def erase(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Also while the feature is off (core.release.ALWAYS_JOBS): what somebody took back must go, and so must old
    conversations. Starts nothing and tells nobody anything new."""
    now = now or utcnow()
    return {"closed": finish_closing(db, now), "forgotten": purge(db, now)}


def tick(db: Session, now: datetime | None = None) -> dict[str, Any]:
    now = now or utcnow()
    erased = erase(db, now)
    if not service.flag_enabled():
        return {"skipped": "off", **erased}
    return {**erased, "passed_on": release_due(db, now), "checked": service.recheck_evidence(db), "published": service.publish_pools(db)}
