"""Shared small helpers: flag, loading with row locks, roles, notices, limits, time."""
from __future__ import annotations

import logging
import os
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import release
from agora.core.errors import BadRequest, NotFound
from agora.core.groups import is_member, membership
from agora.core.models import GroupMember, User

from .models import Enrollment, Finding, Programme

log = logging.getLogger("agora.outsidetesters")
FLAG = "AGORA_FLAG_OUTSIDE_TESTERS"
SEVERITIES = ("low", "medium", "high", "critical")
DOMAINS = ("factual_correctness", "reasoning", "calculation", "citation_accuracy", "instruction_following",
           "bias_fairness", "privacy_leakage", "robustness")


def enabled() -> bool:
    return os.environ.get(FLAG, "0") == "1"


def paid_available() -> bool:
    return release.is_running("escrow")


def aware(dt: datetime | None) -> datetime | None:
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=UTC)


def iso(dt: datetime | None) -> str | None:
    d = aware(dt)
    return d.isoformat() if d else None


def is_gone(user_id: str | None) -> bool:
    return not user_id or user_id.startswith("deleted")


def plain(text: str) -> str:
    """Trimmed, without U+0000, which Postgres cannot store."""
    return text.replace("\x00", "").strip()


def required(text: str, what: str, max_len: int) -> str:
    out = plain(text)[:max_len]
    if not out:
        raise BadRequest(f"{what} cannot be empty")
    return out


def limit(db: Session, user_id: str, action: str, count: int, seconds: int) -> None:
    from agora.modules.moderation import api as moderation

    if not moderation.allow_action(db, user_id, f"outsidetesters.{action}", count, seconds):
        raise HTTPException(status_code=429, detail="Too many of these in a short time. Try again later.")


def is_owner(db: Session, p: Programme, user_id: str) -> bool:
    return is_member(db, p.owner_group_id, user_id)


def owner_admin(db: Session, p: Programme, user_id: str) -> bool:
    m = membership(db, p.owner_group_id, user_id)
    return m is not None and m.role == "admin"


def admin_ids(db: Session, group_id: str) -> list[str]:
    q = (select(GroupMember.user_id).join(User, User.id == GroupMember.user_id)
         .where(GroupMember.group_id == group_id, GroupMember.left_at.is_(None), GroupMember.role == "admin",
                User.is_agent.is_(False), User.status == "active").order_by(GroupMember.joined_at).limit(50))
    return list(db.execute(q).scalars())


def enrollment(db: Session, p: Programme, user_id: str) -> Enrollment | None:
    return db.execute(select(Enrollment).where(Enrollment.programme_id == p.id, Enrollment.tester_id == user_id)
                      ).scalar_one_or_none()


def get_programme(db: Session, pid: str, viewer_id: str | None = None, lock: bool = False) -> Programme:
    """With `viewer_id`: somebody who has a block with the person running the programme gets the same 404 as for a
    programme that does not exist, unless they already take part in it."""
    if lock:
        db.flush()
        p = db.get(Programme, pid, with_for_update=True, populate_existing=True)
    else:
        p = db.get(Programme, pid)
    if p is None or (viewer_id is not None and not may_see(db, p, viewer_id)):
        raise NotFound("programme not found")
    return p


def may_see(db: Session, p: Programme, user_id: str) -> bool:
    if user_id in (p.created_by, p.arbiter_id) or is_owner(db, p, user_id) or enrollment(db, p, user_id):
        return True
    if is_gone(p.created_by):
        return True
    from agora.modules.moderation import api as moderation

    return not moderation.is_blocked(db, user_id, p.created_by)


def get_finding(db: Session, p: Programme, fid: str, lock: bool = False) -> Finding:
    if lock:
        db.flush()
        f = db.get(Finding, fid, with_for_update=True, populate_existing=True)
    else:
        f = db.get(Finding, fid)
    if f is None or f.programme_id != p.id:
        raise NotFound("finding not found")
    return f


def notify(db: Session, user_ids: str | list[str] | None, title: str, p: Programme, finding: Finding | None = None) -> None:
    """Title says what happened, body is the programme's title. Never a finding's title or text (these go to phones)."""
    from agora.core.notify import notify as send

    ids = [user_ids] if isinstance(user_ids, str) else list(user_ids or [])
    data = {"programme_id": p.id, **({"finding_id": finding.id} if finding is not None else {})}
    for uid in dict.fromkeys(ids):
        if not is_gone(uid):
            send(db, uid, "outsidetesters", title, p.title, data)
