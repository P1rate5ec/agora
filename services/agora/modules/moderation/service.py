"""Moderation logic: blocks, reports, enforcement, appeals, rate limiting, data export."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import case, delete, func, or_, select, text
from sqlalchemy.orm import Session

from agora.core import events, sideeffects
from agora.core.bridge import get_chat_bridge, get_social_bridge
from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify

from . import content, evidence, freeze, newcomers, reports, safety, telling
from .appeals import actions_for, decide_appeal, file_appeal, open_appeals  # noqa: F401 - one door for callers

# The engine side of blocks (outbox handler bodies, nightly reconcile) lives in engine_blocks.py; these names stay
# importable from here (handlers.py, api.py, block/unblock below).
from .engine_blocks import (  # noqa: F401
    CHAT_BLOCK,
    FEED_BLOCK,
    _enqueue_engine_block,
    apply_chat_block,
    apply_feed_block,
    engine_block_key,
    reconcile_engine_blocks,
)
from .models import Appeal, AuditLog, Block, ModAction, RateEvent, Report

log = logging.getLogger("agora.moderation")

TARGET_KINDS = ("user", "chat_message", "feed_status", "profile", "group", "agent", "question", "question_post", "content", "other")
REASONS = ("spam", "harassment", "hate", "sexual", "violence", "self_harm", "impersonation", "scam", "minor", "other")
# A person may be in danger: staff are told at once, not with the next batch (staffaudit/alerts.py).
URGENT_REASONS = ("minor", "self_harm", "violence")
RESOLUTIONS = ("dismiss", "warn", "remove_content", "suspend", "ban")
_USER_KINDS = ("user", "profile", "agent")


def audit(db: Session, actor_id: str, action: str, subject_type: str, subject_id: str, detail: dict | None = None) -> None:
    db.add(AuditLog(actor_id=actor_id, action=action, subject_type=subject_type, subject_id=subject_id, detail=detail or {}))


# ---------------------------------------------------------------- blocks
def is_blocked(db: Session, a: str, b: str) -> bool:
    return db.execute(
        select(Block.id).where(
            or_((Block.blocker_id == a) & (Block.blocked_id == b), (Block.blocker_id == b) & (Block.blocked_id == a))
        ).limit(1)
    ).first() is not None


def blocked_ids(db: Session, user_id: str) -> set[str]:
    rows = db.execute(select(Block.blocker_id, Block.blocked_id).where(or_(Block.blocker_id == user_id, Block.blocked_id == user_id))).all()
    return {b if a == user_id else a for a, b in rows}


def blocked_by(db: Session, user_id: str) -> set[str]:
    return set(db.execute(select(Block.blocker_id).where(Block.blocked_id == user_id)).scalars())


def blocks_by(db: Session, user_id: str) -> list[Block]:
    return list(db.execute(select(Block).where(Block.blocker_id == user_id).order_by(Block.created_at)).scalars())


def block(db: Session, blocker_id: str, blocked_id: str) -> Block:
    if blocker_id == blocked_id:
        raise BadRequest("you cannot block yourself")
    target = db.get(User, blocked_id)
    me = db.get(User, blocker_id)
    if target is None or me is None:
        raise NotFound("user not found")
    row = db.execute(select(Block).where(Block.blocker_id == blocker_id, Block.blocked_id == blocked_id)).scalar_one_or_none()
    if row is None:
        row = Block(blocker_id=blocker_id, blocked_id=blocked_id)
        db.add(row)
        db.flush()
        _enqueue_engine_block(db, blocker_id, blocked_id)
        audit(db, blocker_id, "block", "user", blocked_id)
        events.publish(db, "moderation.blocked", {"blocker_id": blocker_id, "blocked_id": blocked_id})
    return row


def unblock(db: Session, blocker_id: str, blocked_id: str) -> bool:
    row = db.execute(select(Block).where(Block.blocker_id == blocker_id, Block.blocked_id == blocked_id)).scalar_one_or_none()
    if row is None:
        return False
    db.delete(row)
    db.flush()
    _enqueue_engine_block(db, blocker_id, blocked_id)  # the chat handler keeps the chat mute while a personal mute stands
    audit(db, blocker_id, "unblock", "user", blocked_id)
    events.publish(db, "moderation.unblocked", {"blocker_id": blocker_id, "blocked_id": blocked_id})
    return True



# ---------------------------------------------------------------- reports
def create_report(
    db: Session, reporter_id: str | None, kind: str, target_id: str, reason: str, details: str = "",
    evidence_ids: list[str] | None = None, target_user_id: str | None = None, source: str = "user",
) -> Report:
    if kind not in TARGET_KINDS:
        raise BadRequest(f"target kind must be one of {', '.join(TARGET_KINDS)}")
    if reason not in REASONS:
        raise BadRequest(f"reason must be one of {', '.join(REASONS)}")
    claimed = None
    if reporter_id is not None:  # a member's report: the target comes from the reported object (audit N11)
        claimed = target_user_id if target_user_id and target_user_id != target_id else None
        target_user_id = reports.bind_target(db, kind, target_id)
        if target_user_id == reporter_id and content.is_shared(db, kind, target_id):
            target_user_id = None  # they mean what the others wrote: staff say whose words it is after reading them
    elif kind in _USER_KINDS:
        target_user_id = target_user_id or target_id
    elif target_user_id is None:
        target_user_id = reports.bind_target(db, kind, target_id) if kind in ("content", "other") else None
    if reporter_id and target_user_id == reporter_id:
        raise BadRequest("you cannot report yourself")
    rep = Report(
        reporter_id=reporter_id, source=source, target_kind=kind, target_id=target_id, target_user_id=target_user_id,
        claimed_user_id=claimed,
        reason=reason, details=details[:2000], evidence_ids=list(evidence_ids or [])[:10],
    )
    db.add(rep)
    db.flush()
    events.publish(db, "moderation.report_created", {"report_id": rep.id, "kind": kind, "source": source})
    return rep


def auto_flag(db: Session, kind: str, target_id: str, user_id: str | None, reasons: list[str]) -> Report | None:
    """Queue content that failed the filter (one open item per target). Stores reason codes, never the text."""
    serialize(db, f"moderation.auto_flag:{kind}:{target_id}")
    dup = db.execute(select(Report.id).where(Report.target_kind == kind, Report.target_id == target_id, Report.source == "auto")).first()
    if dup:
        return None
    return create_report(db, None, kind, target_id, "spam" if any(r.startswith("spam") for r in reasons) else "other",
                         "auto-flagged: " + ", ".join(reasons), target_user_id=user_id, source="auto")


def queue(db: Session, status: str | None = "open", limit: int = 50, offset: int = 0) -> list[Report]:
    # Someone may be in danger: those first. Then the longest waiting.
    stmt = (select(Report).order_by(case((Report.reason.in_(URGENT_REASONS), 0), else_=1), Report.created_at)
            .limit(min(limit, 200)).offset(offset))
    if status == "pending":  # open, assigned and awaiting a second moderator
        stmt = stmt.where(Report.status != "resolved")
    elif status == "open":  # needs action: new reports and bans waiting for a second moderator (audit N11)
        stmt = stmt.where(Report.status.in_(("open", reports.AWAITING)))
    elif status:
        stmt = stmt.where(Report.status == status)
    return list(db.execute(stmt).scalars())


def open_work(db: Session, since: datetime | None, now: datetime, overdue_hours: int) -> dict[str, int]:
    def count(model: Any, *where: Any) -> int:
        return int(db.scalar(select(func.count()).select_from(model).where(*where)) or 0)

    waiting, urgent, appeal = Report.status != "resolved", Report.reason.in_(URGENT_REASONS), Appeal.status == "open"

    def fresh(model: Any) -> list[Any]:
        return [model.created_at <= now] + ([model.created_at > since] if since else [])

    return {"reports": count(Report, waiting), "reports_new": count(Report, waiting, ~urgent, *fresh(Report)),
            "urgent_new": count(Report, waiting, urgent, *fresh(Report)),
            "reports_overdue": count(Report, waiting, Report.created_at <= now - timedelta(hours=overdue_hours)),
            "appeals": count(Appeal, appeal), "appeals_new": count(Appeal, appeal, *fresh(Appeal))}


def waiting(db: Session) -> dict[str, dict[str, Any]]:
    def one(model: Any, where: Any) -> dict[str, Any]:
        n, oldest = db.execute(select(func.count(), func.min(model.created_at)).where(where)).one()
        return {"count": int(n), "oldest_at": oldest}

    return {"reports": one(Report, Report.status != "resolved"), "appeals": one(Appeal, Appeal.status == "open")}


def _report(db: Session, report_id: str) -> Report:
    rep = db.get(Report, report_id)
    if rep is None:
        raise NotFound("report not found")
    return rep


def assign(db: Session, report_id: str, moderator_id: str) -> Report:
    rep = _report(db, report_id)
    if rep.status == "resolved":
        raise Conflict("already resolved")
    rep.status, rep.assigned_to = ("assigned" if rep.status != reports.AWAITING else rep.status), moderator_id
    audit(db, moderator_id, "report.assign", "report", rep.id)
    return rep


def resolve(db: Session, report_id: str, moderator_id: str, action: str, note: str = "", actor_is_admin: bool = False,
            target_user_id: str | None = None, without_copy: bool = False) -> Report:
    """Rules in reports.py (audit N11): server-bound targets, no acting on your own report, two-person bans.
    `without_copy`: remove content even if the evidence copy cannot be made (evidence.py)."""
    if action not in RESOLUTIONS:
        raise BadRequest(f"action must be one of {', '.join(RESOLUTIONS)}")
    serialize(db, f"moderation.resolve:{report_id}")
    rep = _report(db, report_id)
    if action in reports.TWO_PERSON and (rep.target_user_id or target_user_id):
        # Before anything is written: a freeze that ends holds this lock while it updates its own report.
        lock_account(db, str(rep.target_user_id or target_user_id))
    db.refresh(rep)
    return reports.resolve(db, rep, moderator_id, action, note, actor_is_admin, target_user_id, without_copy)


def apply_resolution(db: Session, rep: Report, moderator_id: str, action: str, note: str = "",
                     without_copy: bool = False) -> Report:
    if action == "remove_content":
        evidence.on_removal(db, rep, moderator_id, without_copy)  # before anything is deleted
        content.take_down(db, rep, note)  # raises when there is nothing to take down: nobody is told a falsehood
    elif action == "dismiss":
        content.settle(db, rep)
    _close(db, rep, moderator_id, action, note)
    for twin in _twins(db, rep) if action in ("dismiss", "remove_content") else ():  # one decision about one thing
        _close(db, twin, moderator_id, action, note)
    if action != "dismiss" and rep.target_user_id:
        act = ModAction(user_id=rep.target_user_id, kind=action, report_id=rep.id, reason=note[:2000], actor_id=moderator_id)
        db.add(act)
        db.flush()
        if action == "remove_content":
            events.publish(db, "moderation.content_removed", {"kind": rep.target_kind, "target_id": rep.target_id, "user_id": act.user_id})
        if action in ("warn", "remove_content"):
            telling.tell_author(db, rep, act)
        else:
            _enforce(db, act.user_id, action, act, moderator_id)
    elif action == "remove_content":  # nobody to tell (the author is not known), but it still comes down
        events.publish(db, "moderation.content_removed", {"kind": rep.target_kind, "target_id": rep.target_id, "user_id": None})
    return rep


def _close(db: Session, rep: Report, moderator_id: str, action: str, note: str) -> None:
    rep.status, rep.resolution, rep.resolution_note = "resolved", action, note[:2000]
    rep.resolved_by, rep.resolved_at = moderator_id, utcnow()
    audit(db, moderator_id, f"report.resolve.{action}", "report", rep.id,
          {"target_user_id": rep.target_user_id, "proposed_by": rep.proposed_by})


def _twins(db: Session, rep: Report) -> list[Report]:
    """Other undecided reports about the same thing. A proposed suspension or ban keeps waiting for its second person."""
    if rep.source == "staff":
        return []
    return list(db.scalars(select(Report).where(
        Report.target_kind == rep.target_kind, Report.target_id == rep.target_id, Report.id != rep.id,
        Report.source != "staff", Report.status.in_(("open", "assigned")))))


def lock_account(db: Session, user_id: str) -> None:
    """One at a time: everything that closes or opens this account (freeze, its end, suspension, ban, unban, appeal)."""
    serialize(db, f"moderation.staff_action:{user_id}")


def _enforce(db: Session, user_id: str, kind: str, act: ModAction, actor_id: str) -> None:
    lock_account(db, user_id)
    user = db.get(User, user_id, populate_existing=True)  # as it is now, after waiting for the lock
    if user is None:
        raise NotFound("user not found")
    before = freeze.supersede(db, user_id, act)  # a freeze ends here: this action no longer ends by itself
    act.prior_status = before or (user.status if user.status != "banned" else None)
    user.status = "banned"  # suspend and ban both stop sign-in (auth rejects banned); the action row keeps the difference
    # Engine side after commit, retried (outbox). The handlers re-check that the account is still banned.
    sideeffects.enqueue(db, CHAT_DEACTIVATE, {"user_id": user_id}, key=f"{CHAT_DEACTIVATE}:{user_id}")
    sideeffects.enqueue(db, FEED_SUSPEND, {"user_id": user_id}, key=f"{FEED_SUSPEND}:{user_id}")
    events.publish(db, "user.banned", {"user_id": user_id, "kind": kind, "action_id": act.id, "by": actor_id})
    telling.tell_closed(db, act)


CHAT_DEACTIVATE, FEED_SUSPEND = "moderation.chat_deactivate", "moderation.feed_suspend"


def apply_chat_deactivate(db: Session, user_id: str) -> None:
    user = db.get(User, user_id)
    if user is not None and user.status == "banned" and user.zulip_user_id:
        get_chat_bridge().deactivate_user(user.zulip_user_id)


def apply_feed_suspend(db: Session, user_id: str) -> None:
    user = db.get(User, user_id)
    if user is not None and user.status == "banned" and user.mastodon_account_id:
        get_social_bridge().suspend_account(user.mastodon_account_id)


def ban_user(db: Session, user_id: str, actor_id: str, kind: str = "ban", reason: str = "") -> ModAction:
    """Direct enforcement without a report (admin tooling)."""
    if kind not in ("suspend", "ban"):
        raise BadRequest("kind must be suspend or ban")
    act = ModAction(user_id=user_id, kind=kind, reason=reason[:2000], actor_id=actor_id)
    db.add(act)
    db.flush()
    _enforce(db, user_id, kind, act, actor_id)
    audit(db, actor_id, f"user.{kind}", "user", user_id)
    return act


def unban_user(db: Session, user_id: str, actor_id: str, actor_is_admin: bool = False) -> None:
    lock_account(db, user_id)
    user = db.get(User, user_id, populate_existing=True)
    if user is None:
        raise NotFound("user not found")
    if user.status != "banned":
        raise Conflict("user is not suspended or banned")
    if (frozen := freeze.active_for(db, user_id)) is not None:
        freeze.may_lift(frozen, actor_is_admin)
    now, prior = utcnow(), None
    for act in db.execute(select(ModAction).where(ModAction.user_id == user_id, ModAction.active.is_(True),
                                                  ModAction.kind.in_(freeze.CLOSING)).order_by(ModAction.created_at.desc())).scalars():
        act.active, act.lifted_at, prior = False, now, act.prior_status or prior
    db.flush()
    if frozen is not None:
        return freeze.lift_after_appeal(db, frozen, actor_id, "")
    user.status = freeze.restored_status(user, prior)
    audit(db, actor_id, "user.unban", "user", user_id)
    events.publish(db, "user.unbanned", {"user_id": user_id, "by": actor_id})
    notify(db, user_id, "moderation.restored", "Your account was restored")


def audit_log(db: Session, limit: int = 100, offset: int = 0) -> list[AuditLog]:
    return list(db.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(min(limit, 500)).offset(offset)).scalars())


# ---------------------------------------------------------------- rate limiting
def serialize(db: Session, key: str) -> None:
    """Serialize a check-then-insert on `key` until the caller's transaction ends (audit M2). Postgres: a
    transaction-scoped advisory lock, shared by every app process on the database. SQLite serializes writers."""
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": key})


def allow_action(db: Session, user_id: str, action: str, limit: int, per_seconds: int) -> bool:
    """Sliding window: allow (and record) if fewer than `limit` of `action` happened in the last `per_seconds`.
    A new account also has the
    daily limits of newcomers.py. The count and the insert run under a per-(user, action) lock, so parallel requests cannot exceed `limit`."""
    serialize(db, f"moderation.rate:{user_id}:{action}")
    now = utcnow()
    cutoff = now - timedelta(seconds=per_seconds)
    db.execute(delete(RateEvent).where(RateEvent.created_at < now - timedelta(days=1), RateEvent.action == action))

    def used(since: datetime) -> int:
        return db.execute(select(func.count()).select_from(RateEvent).where(
            RateEvent.user_id == user_id, RateEvent.action == action, RateEvent.created_at >= since)).scalar_one()

    if used(cutoff) >= limit:
        return False
    cap = newcomers.daily_cap(db, user_id, action)
    if cap is not None and used(now - timedelta(days=1)) >= cap:
        return False
    db.add(RateEvent(user_id=user_id, action=action, created_at=now))
    db.flush()
    return True


# ---------------------------------------------------------------- data lifecycle
def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    def d(r: Any, *cols: str) -> dict[str, Any]:
        return {c: (v.isoformat() if hasattr(v, "isoformat") else v) for c in cols for v in [getattr(r, c)]}

    blocks = db.execute(select(Block).where(Block.blocker_id == user_id)).scalars()
    reports = db.execute(select(Report).where(Report.reporter_id == user_id)).scalars()
    appeals = db.execute(select(Appeal).where(Appeal.user_id == user_id)).scalars()
    return {
        "blocks": [d(b, "blocked_id", "created_at") for b in blocks],
        "reports_filed": [d(r, "id", "target_kind", "target_id", "reason", "details", "status", "created_at") for r in reports],
        "actions_against_me": [d(a, "id", "kind", "reason", "active", "created_at", "expires_at") for a in actions_for(db, user_id)],
        "appeals": [d(a, "id", "action_id", "text", "status", "created_at") for a in appeals],
        "safety": safety.export_user_data(db, user_id),
    }


def erase_user(db: Session, user_id: str) -> None:
    """On user.deleted: drop blocks and rate events, detach the reporter from reports. Reports about the user, actions and
    the audit log are kept (safety and legal record) but hold no profile data."""
    db.execute(delete(Block).where(or_(Block.blocker_id == user_id, Block.blocked_id == user_id)))
    db.execute(delete(RateEvent).where(RateEvent.user_id == user_id))
    for r in db.execute(select(Report).where(Report.reporter_id == user_id)).scalars():
        r.reporter_id, r.details = None, ""
    for a in db.execute(select(Appeal).where(Appeal.user_id == user_id)).scalars():
        a.text = ""
    content.erase_user(db, user_id)
    safety.erase_user(db, user_id)
