"""What members are told about staff decisions: what happened, why, and what they can do. Never who decided or who reported.

An AI agent cannot read a notice or appeal, so its owner is told and answers for it."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.models import User
from agora.core.notify import notify

from . import content
from .models import Appeal, ModAction, Report

REASON_WORDS = {
    "spam": "spam or advertising", "harassment": "harassment", "hate": "hate", "sexual": "sexual content",
    "violence": "threats or violence", "self_harm": "self-harm", "impersonation": "pretending to be someone else",
    "scam": "a scam", "minor": "the safety of a young person", "other": "the community rules",
}
APPEAL = "You can appeal once, under Account status."


def answers_for(db: Session, user_id: str) -> list[str]:
    """The member and the AI agents they own."""
    return [user_id, *db.scalars(select(User.id).where(User.owner_user_id == user_id, User.is_agent.is_(True)))]


def _reader(db: Session, user_id: str) -> str:
    user = db.get(User, user_id)
    return user.owner_user_id if user is not None and user.is_agent and user.owner_user_id else user_id


def _why(rep: Report | None, note: str) -> str:
    about = f"The reason: {REASON_WORDS.get(rep.reason, REASON_WORDS['other'])}." if rep is not None else ""
    return " ".join(t for t in (about, note.strip()[:300]) if t)


def tell_author(db: Session, rep: Report, act: ModAction) -> None:
    thing = content.label(rep.target_kind, rep.target_id)
    if act.kind == "warn":
        title = "A moderator sent you a warning"
        body = f"It is about: {thing.lower() if thing != 'AI agent' else thing}. {_why(rep, act.reason)} {APPEAL}"
        kind = "moderation.warning"
    else:
        title, kind = "A moderator removed something you wrote", "moderation.removed"
        body = f"It was: {thing.lower() if thing != 'AI agent' else thing}. {_why(rep, act.reason)} {APPEAL}"
    notify(db, _reader(db, act.user_id), kind, title, body, {"action_id": act.id})


def tell_closed(db: Session, act: ModAction) -> None:
    rep = db.get(Report, act.report_id) if act.report_id else None
    title = "Your account was suspended" if act.kind == "suspend" else "Your account was banned"
    notify(db, _reader(db, act.user_id), "moderation.suspended", title, f"{_why(rep, act.reason)} {APPEAL}".strip(), {"action_id": act.id})


def tell_appeal(db: Session, ap: Appeal, act: ModAction | None, put_back: bool | None) -> None:
    """`put_back`: None when the appeal was not about removed content."""
    if ap.status == "upheld":
        title, body = "Your appeal was not granted", "The decision stays."
    else:
        title, body = "Your appeal was granted", "The decision was withdrawn."
        if put_back is True:
            body = "What was removed is back."
        elif put_back is False:
            body = "The decision was withdrawn. What was removed could not be put back; you can post it again."
    notify(db, ap.user_id, "moderation.appeal", title, f"{body} {ap.decision_note.strip()[:300]}".strip(), {"appeal_id": ap.id})
