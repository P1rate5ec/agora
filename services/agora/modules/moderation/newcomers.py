"""Lower daily limits for the first days of an account, for the actions that put something in front of many people.
Spam accounts are used within hours of joining; an ordinary new member does not reach these numbers. Set
AGORA_NEW_ACCOUNT_HOURS (default 72; 0 switches this off)."""
from __future__ import annotations

from datetime import UTC, timedelta

from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.core.models import User

from . import settings

# action (as given to allow_action) -> how many in 24 hours while the account is new. The normal limit still applies.
PER_DAY = {
    "requests.send": 10, "groups.create": 5, "groups.link": 5, "groups.join_request": 10,
    "questions.ask": 6, "questions.post": 40, "feed.post": 15, "feed.reply": 40, "surveys.comment": 20,
    "secondopinion.escalate": 6, "frontdesk.ask.user": 15, "overmyshoulder.request": 6, "business.raise_hand": 8,
    "coopmodel.invite": 10, "frontdesk.invite": 10, "nearmiss.invite": 10, "manyhands.recruit": 10, "handover.request": 8,
}


def new_for() -> timedelta:
    return timedelta(hours=settings.new_account_hours())


def is_new(db: Session, user_id: str) -> bool:
    """The account (for an AI agent: its owner's) was made in the last days. False for ids that are not members."""
    user = db.get(User, user_id)
    if user is not None and user.is_agent and user.owner_user_id:
        user = db.get(User, user.owner_user_id)
    if user is None or user.created_at is None:
        return False
    made = user.created_at if user.created_at.tzinfo else user.created_at.replace(tzinfo=UTC)
    return made > utcnow() - new_for()


def daily_cap(db: Session, user_id: str, action: str) -> int | None:
    """The limit for 24 hours that applies because the account is new; None when none does."""
    cap = PER_DAY.get(action)
    return cap if cap is not None and is_new(db, user_id) else None
