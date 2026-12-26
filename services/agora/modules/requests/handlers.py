from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core import sideeffects
from agora.core.events import subscribe

from . import group_interviews, intro, service


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    uid = payload.get("user_id")
    if uid:
        service.purge_user(db, uid)


@subscribe("moderation.blocked")
def on_blocked(db: Session, payload: dict[str, Any]) -> None:
    a, b = payload.get("blocker_id"), payload.get("blocked_id")
    if a and b:
        service.purge_pair(db, a, b)


@subscribe("group.member_joined")
def on_group_member_joined(db: Session, payload: dict[str, Any]) -> None:
    gid, uid = payload.get("group_id"), payload.get("user_id")
    if gid and uid:
        group_interviews.on_room_joined(db, gid, uid)


@sideeffects.handler(service.INTRO_DM)
def _open_intro_dm(db: Session, payload: dict[str, Any]) -> None:
    intro.open_intro_dm(db, payload["interview_id"])


@subscribe("group.channel_ready")
def on_group_channel_ready(db: Session, payload: dict[str, Any]) -> None:
    """A group interview's channel is made after commit (Kimi M5): fill the interview's conversation id then."""
    from sqlalchemy import update

    from .models import Interview

    gid, cid = payload.get("group_id"), payload.get("channel_id")
    if gid and cid:
        db.execute(update(Interview).where(Interview.interview_group_id == gid, Interview.conversation_id.is_(None))
                   .values(conversation_id=str(cid)).execution_options(synchronize_session="fetch"))
