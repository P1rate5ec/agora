"""Appeals: one per action, decided by someone who did not take the action."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import Conflict, Forbidden, NotFound
from agora.core.models import User

from . import content, freeze, telling
from .models import Appeal, ModAction, Report


def actions_for(db: Session, user_id: str) -> list[ModAction]:
    """Against the member, or against an AI agent of theirs: its owner answers for it."""
    return list(db.execute(select(ModAction).where(ModAction.user_id.in_(telling.answers_for(db, user_id)))
                           .order_by(ModAction.created_at.desc())).scalars())


def file_appeal(db: Session, user_id: str, action_id: str, text: str) -> Appeal:
    from . import service

    act = db.get(ModAction, action_id)
    if act is None or act.user_id not in telling.answers_for(db, user_id):
        raise NotFound("action not found")
    service.lock_account(db, user_id)
    db.refresh(act)
    if act.kind == freeze.KIND and not act.active and (now := freeze.closing_action(db, user_id)) is not None:
        action_id = now.id  # the freeze was replaced: what the member asks for is the account back
    if db.execute(select(Appeal.id).where(Appeal.action_id == action_id)).first():
        raise Conflict("this action was already appealed")
    ap = Appeal(action_id=action_id, user_id=user_id, text=text[:4000])
    db.add(ap)
    db.flush()
    service.audit(db, user_id, "appeal.file", "action", action_id)
    return ap


def decide_appeal(db: Session, appeal_id: str, moderator_id: str, overturn: bool, note: str = "",
                  actor_is_admin: bool = False) -> Appeal:
    from . import service

    ap = db.get(Appeal, appeal_id)
    if ap is None:
        raise NotFound("appeal not found")
    service.lock_account(db, ap.user_id)
    db.refresh(ap)  # it may have been answered, or moved to another action, meanwhile
    if ap.status != "open":
        raise Conflict("appeal already decided")
    act = db.get(ModAction, ap.action_id, populate_existing=True)
    if act and act.user_id == moderator_id:
        raise Forbidden("you cannot decide your own appeal")
    rep = db.get(Report, act.report_id) if act and act.report_id else None
    proposer = rep.proposed_by if rep is not None else None
    frozen = act if act and act.kind == freeze.KIND and act.active else None
    if act and act.kind == freeze.KIND and overturn:  # in the member's favour: whoever may lift it may grant the appeal
        freeze.may_lift(act, actor_is_admin)
    elif act and moderator_id in (act.actor_id, proposer):
        raise Forbidden("another moderator must decide an appeal against your own action")
    ap.status, ap.decided_by, ap.decision_note = ("overturned" if overturn else "upheld"), moderator_id, note[:2000]
    service.audit(db, moderator_id, f"appeal.{ap.status}", "appeal", ap.id)
    if overturn and act:
        user = db.get(User, act.user_id)
        if frozen:
            freeze.lift_after_appeal(db, frozen, moderator_id, note)
        elif act.kind in ("suspend", "ban") and act.active and user and user.status == "banned":
            service.unban_user(db, act.user_id, moderator_id, actor_is_admin)
        act.active = False
    back = content.put_back(db, rep) if overturn and act and act.kind == "remove_content" and rep is not None else None
    telling.tell_appeal(db, ap, act, back)
    return ap


def open_appeals(db: Session) -> list[Appeal]:
    return list(db.execute(select(Appeal).where(Appeal.status == "open").order_by(Appeal.created_at)).scalars())
