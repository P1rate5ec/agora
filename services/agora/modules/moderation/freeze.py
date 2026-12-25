"""Emergency freeze: ONE staff member pauses an account at once, for a short time, reversibly. Off unless the operator
turns it on (AGORA_STAFF_FREEZE=admin|moderator, settings.py).

- While frozen the account is `banned` for the rest of Agora: every request is refused (existing sessions included), it
  cannot sign in to chat or feed (account module), and its posts and profile are hidden. Nothing is deleted: when the
  freeze ends the account goes back to the status it had. Chat messages already sent stay where they are.
- The member is told at once (also by e-mail) why, until when, and where to appeal (/account-status).
- It ends by itself after AGORA_STAFF_FREEZE_HOURS. A freeze also proposes a suspension: only when a DIFFERENT staff member
  confirms that does the account stay closed. One person can never make it permanent, nor renew it at will
  (AGORA_STAFF_FREEZE_REPEAT_DAYS).
- Limits per staff member and for all moderators together bound what one taken-over staff account can do. Nobody can
  freeze an admin or themselves, and only an admin can freeze somebody who does staff work.
- The staff member who froze may always lift it; a freeze set by an admin is lifted by an admin only.
Everything is written to the moderation audit log; the routes add the staff audit log. Callers own the transaction.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.auth import age_passed
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.meetings import web_url
from agora.core.models import User
from agora.core.notify import notify

from . import settings
from .models import Appeal, AuditLog, ModAction, Report

KIND = "freeze"
CLOSING = ("suspend", "ban")
MIN_REASON = 10
STAFF_DAYS = 90
LOCK = "moderation.freeze"
SUSPEND_PROPOSAL = "Frozen by one staff member; confirm to keep the account closed. Reason given: "


def _aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=UTC) if dt is not None and dt.tzinfo is None else dt


def active_for(db: Session, user_id: str) -> ModAction | None:
    return db.execute(select(ModAction).where(ModAction.user_id == user_id, ModAction.kind == KIND, ModAction.active.is_(True))
                      .order_by(ModAction.created_at.desc())).scalars().first()


def closing_action(db: Session, user_id: str) -> ModAction | None:
    """The suspension or ban that keeps this account closed."""
    return db.scalars(select(ModAction).where(ModAction.user_id == user_id, ModAction.kind.in_(CLOSING), ModAction.active.is_(True))
                      .order_by(ModAction.created_at.desc())).first()


def does_staff_work(db: Session, user_id: str) -> bool:
    """Handled a report, proposal, appeal, freeze or evidence in the last 90 days. The moderator role lives in the sign-in
    service, not in this database, so the moderation log stands in for it."""
    marks = ("report.", "staff.", "appeal.upheld", "appeal.overturned", "freeze.", "evidence.")
    return db.execute(select(AuditLog.id).where(
        AuditLog.actor_id == user_id, AuditLog.created_at >= utcnow() - timedelta(days=STAFF_DAYS),
        or_(*(AuditLog.action.startswith(m, autoescape=True) for m in marks))).limit(1)).first() is not None


def _started(db: Session, since: datetime, *where: Any) -> int:
    return int(db.scalar(select(func.count()).select_from(ModAction).where(
        ModAction.kind == KIND, ModAction.created_at >= since, *where)) or 0)


def status(db: Session, actor_id: str, actor_is_admin: bool) -> dict[str, Any]:
    """What the staff screen shows before anyone presses the button."""
    s = settings.freeze()
    used = _started(db, utcnow() - timedelta(days=1), ModAction.actor_id == actor_id)
    return {"allowed": s.who == "moderator" or (s.who == "admin" and actor_is_admin), "who": s.who, "hours": s.hours,
            "left_today": max(0, s.per_day - used)}


def _check_actor(db: Session, actor_id: str, actor_is_admin: bool, now: datetime) -> settings.FreezeSettings:
    s = settings.freeze()
    if s.who == "off":
        raise Conflict("the emergency freeze is not switched on")
    if s.who == "admin" and not actor_is_admin:
        raise Forbidden("only an admin can use the emergency freeze")
    day = now - timedelta(days=1)
    if (_started(db, day, ModAction.actor_id == actor_id) >= s.per_day
            or (not actor_is_admin and _started(db, day, ModAction.actor_is_admin.is_not(True)) >= s.all_per_day)):
        raise HTTPException(429, "the daily number of emergency freezes is used up; ask another staff member")
    return s


def _check_target(db: Session, actor_id: str, actor_is_admin: bool, user_id: str) -> User:
    target = db.get(User, user_id, populate_existing=True)
    if target is None or target.status == "deleted":
        raise NotFound("user not found")
    if target.is_admin:
        raise Forbidden("an admin account cannot be frozen")
    if target.is_agent:
        raise BadRequest("this is an AI agent; freeze the member who owns it")
    if not actor_is_admin and does_staff_work(db, user_id):
        raise Forbidden("only an admin can freeze a staff member")
    if target.status == "banned":
        raise Conflict("this account is already closed or frozen")
    return target


def freeze(db: Session, actor_id: str, actor_is_admin: bool, user_id: str, reason: str) -> ModAction:
    from . import service

    reason = " ".join((reason or "").split())
    if len(reason) < MIN_REASON:
        raise BadRequest(f"write a reason of at least {MIN_REASON} characters; the member reads it")
    if user_id == actor_id:
        raise Forbidden("you cannot freeze your own account")
    service.serialize(db, LOCK)  # one at a time: the limits hold when requests arrive in parallel
    service.serialize(db, f"moderation.staff_action:{user_id}")
    now = utcnow()
    s = _check_actor(db, actor_id, actor_is_admin, now)
    target = _check_target(db, actor_id, actor_is_admin, user_id)
    if s.repeat_days and _started(db, now - timedelta(days=s.repeat_days), ModAction.actor_id == actor_id,
                                  ModAction.user_id == user_id):
        raise Forbidden(f"you froze this account in the last {s.repeat_days} days; a different staff member must act now")
    until = now + timedelta(hours=s.hours)
    proposal = _propose_suspension(db, actor_id, user_id, reason)
    act = ModAction(user_id=user_id, kind=KIND, report_id=proposal.id if proposal else None, reason=reason[:2000],
                    actor_id=actor_id, actor_is_admin=actor_is_admin, expires_at=until, prior_status=target.status)
    target.status = "banned"
    db.add(act)
    db.flush()
    service.audit(db, actor_id, "freeze.start", "user", user_id,
                  {"action_id": act.id, "reason": reason[:500], "until": until.isoformat(), "hours": s.hours})
    # The account module closes chat, feed and the sign-in session (queued, retried until they match).
    events.publish(db, "user.banned", {"user_id": user_id, "kind": KIND, "action_id": act.id, "by": actor_id})
    # "security." notices are e-mailed at once: a frozen member cannot open the in-app list.
    notify(db, user_id, "security.account_frozen", "Your Agora account is paused for now",
           f"A moderator paused your account until {until:%Y-%m-%d %H:%M} UTC. Reason: {reason[:500]}\n\n"
           "Until then you can't post, send messages or contact members, and your posts and profile are hidden. Nothing was "
           "deleted. The pause ends by itself unless a second moderator confirms it.\n\n"
           f"If you think this is wrong, sign in and appeal here: {web_url()}/account-status", {"action_id": act.id})
    return act


def _propose_suspension(db: Session, actor_id: str, user_id: str, reason: str) -> Report | None:
    """The queue item with which a second staff member can keep the account closed. None when a colleague's proposal is
    already waiting: a freeze never confirms anything."""
    from . import staff_actions

    if staff_actions._expire_stale(db, staff_actions._pending(db, user_id, "suspend")) is not None:
        return None
    return staff_actions._propose(db, actor_id, user_id, "suspend", SUSPEND_PROPOSAL + reason)


# ---- the end of a freeze
def restored_status(user: User, prior: str | None) -> str:
    """A deactivated account stays deactivated; a paused one stays paused unless its age check passed meanwhile."""
    if prior == "deactivated" or (prior == "pending" and not age_passed(user)):
        return prior
    return "active"


def supersede(db: Session, user_id: str, by: ModAction) -> str | None:
    """A confirmed suspension or ban takes over: the freeze no longer ends anything, and an appeal against it that nobody
    answered yet becomes the appeal against `by`. Returns the status before the freeze."""
    prior = None
    for act in db.scalars(select(ModAction).where(ModAction.user_id == user_id, ModAction.kind == KIND,
                                                  ModAction.active.is_(True))):
        act.active, act.lifted_at, prior = False, utcnow(), act.prior_status
        _close_proposal(db, act, "superseded", None)
        for ap in db.scalars(select(Appeal).where(Appeal.action_id == act.id, Appeal.status == "open")):
            ap.action_id = by.id
    return prior


def _close_proposal(db: Session, act: ModAction, how: str, by: str | None) -> None:
    proposal = db.get(Report, act.report_id) if act.report_id else None
    if proposal is not None and proposal.status != "resolved" and proposal.proposed_by == act.actor_id:
        proposal.status, proposal.resolution, proposal.resolution_note = "resolved", "dismiss", f"freeze {how}"
        proposal.resolved_at, proposal.resolved_by = utcnow(), by


def _end(db: Session, act: ModAction, by: str, how: str, note: str = "") -> None:
    from . import service

    act.active, act.lifted_at = False, utcnow()
    db.flush()
    user = db.get(User, act.user_id, populate_existing=True)  # as it is now, after waiting for the lock
    if user is not None and user.status == "banned" and closing_action(db, act.user_id) is None:
        user.status = restored_status(user, act.prior_status)
        db.flush()
        events.publish(db, "user.unbanned", {"user_id": user.id, "by": by})
        notify(db, user.id, "security.account_unfrozen", "Your Agora account is open again",
               "The pause on your account has ended. You can sign in and use Agora as before.", {"action_id": act.id})
    _close_proposal(db, act, how, None if how == "expired" else by)
    service.audit(db, by, f"freeze.{how}", "user", act.user_id, {"action_id": act.id, "note": note[:500]})
    db.flush()


def may_lift(act: ModAction, actor_is_admin: bool) -> None:
    if act.actor_is_admin and not actor_is_admin:
        raise Forbidden("only an admin can lift a freeze set by an admin")


def lift(db: Session, actor_id: str, actor_is_admin: bool, user_id: str, note: str = "") -> ModAction:
    """End it early. Works also while the setting is off, so switching the tool off never leaves an account stuck."""
    from . import service

    if user_id == actor_id:
        raise Forbidden("you cannot lift a freeze on your own account")
    service.serialize(db, f"moderation.staff_action:{user_id}")
    act = active_for(db, user_id)
    if act is None:
        raise Conflict("this account is not frozen")
    may_lift(act, actor_is_admin)
    _end(db, act, actor_id, "lifted", note)
    for ap in db.scalars(select(Appeal).where(Appeal.action_id == act.id, Appeal.status == "open")):
        ap.status, ap.decided_by, ap.decision_note = "overturned", actor_id, (note or "The pause was lifted.")[:2000]
    return act


def lift_after_appeal(db: Session, act: ModAction, actor_id: str, note: str) -> None:
    _end(db, act, actor_id, "lifted", note)


def expire_due(db: Session, now: datetime | None = None, user_id: str | None = None) -> dict[str, int]:
    """Job (every 5 minutes), and when a frozen member opens their account status: end every freeze whose time is up."""
    from . import service

    now = now or utcnow()
    stmt = select(ModAction).where(ModAction.kind == KIND, ModAction.active.is_(True), ModAction.expires_at <= now)
    ended = 0
    for act in db.scalars(stmt.where(ModAction.user_id == user_id) if user_id else stmt).all():
        service.serialize(db, f"moderation.staff_action:{act.user_id}")
        db.refresh(act)
        if act.active and act.expires_at is not None and _aware(act.expires_at) <= _aware(now):  # type: ignore[operator]
            _end(db, act, "system", "expired")
            ended += 1
    return {"expired": ended}
