"""Numbers and small shared rules of "Has Anyone Tried This?"."""
from __future__ import annotations

import hashlib
import hmac
import os
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups as core_groups
from agora.core import release
from agora.core.config import get_settings
from agora.core.errors import BadRequest, Forbidden
from agora.core.models import Group, User

from .models import TallyGroupSettings, TallyQuestion

DEFAULT_K, MIN_K, MAX_K = 3, 3, 20
MAX_GROUPS = 50  # groups asked per question
CANDIDATES = 200  # closest groups looked at before the per-group rules
MAX_WAITING = 25  # undecided questions a group can hold; a fuller inbox gets no new ones
MIN_SIMILARITY = 0.12  # above what two unrelated texts score with the embedding model in use
ASKS_PER_DAY = 5
OPEN_DAYS = 30  # a question ends by itself
KEEP_DECIDED_DAYS = 30  # inbox rows of an ended question
FIRST_LOOK_HOURS = 12
MAX_NOTES = 500
DAY = 86400
OUTCOMES = ("worked", "could_not_reproduce", "mixed")
CHOICES = ("answer", "count", "silent")
UNDECIDED = ("pending", "silent")  # "stay silent" can still be changed while the question is open

# Kinds of group that can be asked -> the feature that owns the kind (None: always there). Interviews, post
# discussions, AI rooms and one-to-one data conversations are never asked.
ASKABLE_KINDS: dict[str, str | None] = {"study": None, "paper_room": "paperrooms", "team": "missingpiece",
                                        "coop": "coopmodel"}


def askable_kinds() -> list[str]:
    return [k for k, m in ASKABLE_KINDS.items() if m is None or release.is_running(m)]


def min_group_age() -> timedelta:
    """A group must have existed this long before it is asked, so nobody can make groups to fit a question."""
    try:
        return timedelta(days=max(0, int(os.environ.get("AGORA_TALLY_MIN_GROUP_AGE_DAYS", "") or 7)))
    except ValueError:
        return timedelta(days=7)


def aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def next_midnight(dt: datetime) -> datetime:
    """The first UTC midnight strictly after `dt`: the only moments at which a tally may change."""
    day = aware(dt).astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return day + timedelta(days=1)


def day_of(dt: datetime | None) -> str | None:
    """A date, never a time of day: exact times would tell the other side more than it should know."""
    return aware(dt).astimezone(UTC).date().isoformat() if dt is not None else None


def person_key(question_id: str, user_id: str) -> str:
    s = get_settings()
    secret = hashlib.sha256(b"agora.tally.responder:" + (s.secrets_key or s.internal_webhook_secret).encode()).digest()
    return hmac.new(secret, f"{question_id}:{user_id}".encode(), hashlib.sha256).hexdigest()


def check_text(text: str, what: str) -> None:
    from agora.modules.moderation import api as moderation

    allowed, reasons = moderation.check_text(text)
    if not allowed:
        from agora.modules.moderation.api import plain_reasons

        raise BadRequest(f"{what} not allowed: " + plain_reasons(reasons))


def settings_row(db: Session, group_id: str) -> TallyGroupSettings | None:
    return db.execute(select(TallyGroupSettings).where(TallyGroupSettings.group_id == group_id)).scalar_one_or_none()


def is_agent(db: Session, user_id: str) -> bool:
    user = db.get(User, user_id)
    return bool(user is None or user.is_agent)


def require_reader(db: Session, group_id: str, user_id: str) -> Group:
    """A member of the group. An AI member only while the group's AI setting lets AI read."""
    core_groups.require_member(db, group_id, user_id)
    group = core_groups.get_group(db, group_id)
    if group.ai_policy == "humans_only" and is_agent(db, user_id):
        raise Forbidden("this group does not let AI read its content")
    return group


def lock_question(db: Session, question_id: str) -> TallyQuestion | None:
    """The question as it is now, locked until the transaction ends. Answering, closing, withdrawing, sending out
    and releasing all take this lock first, so they never interleave."""
    return db.execute(select(TallyQuestion).where(TallyQuestion.id == question_id).with_for_update()
                      .execution_options(populate_existing=True)).scalar_one_or_none()
