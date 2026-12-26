from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.events import subscribe


@subscribe("chat.message")
def on_chat_message(db: Session, payload: dict[str, Any]) -> None:
    from . import dispatch

    if payload.get("is_dm"):
        dispatch.dispatch_dm(db, payload)  # member-bot DMs opened by POST /v1/bots/{bot_id}/dm
        return
    dispatch.dispatch(db, payload)


# The account events below reach this module even while it is switched off (core.release.ALWAYS_EVENTS).
@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    from . import lifecycle

    if payload.get("user_id"):
        lifecycle.erase_user(db, str(payload["user_id"]))


@subscribe("user.deactivated")
def on_user_deactivated(db: Session, payload: dict[str, Any]) -> None:
    from . import lifecycle

    if payload.get("user_id"):
        lifecycle.owner_inactive(db, str(payload["user_id"]))


@subscribe("user.banned")
def on_user_banned(db: Session, payload: dict[str, Any]) -> None:
    from . import lifecycle

    if payload.get("user_id"):
        lifecycle.owner_banned(db, str(payload["user_id"]))


@subscribe("user.unbanned")
def on_user_unbanned(db: Session, payload: dict[str, Any]) -> None:
    from . import lifecycle

    if payload.get("user_id"):
        lifecycle.owner_unbanned(db, str(payload["user_id"]))


@subscribe("group.member_left")
def on_member_left(db: Session, payload: dict[str, Any]) -> None:
    from . import lifecycle

    if payload.get("group_id") and payload.get("user_id"):
        lifecycle.member_left(db, str(payload["group_id"]), str(payload["user_id"]))


@subscribe("group.ai_policy_changed")
@subscribe("group.archived")
@subscribe("group.channel_ready")
def on_group_changed(db: Session, payload: dict[str, Any]) -> None:
    from . import lifecycle

    if payload.get("group_id"):
        lifecycle.group_changed(db, str(payload["group_id"]))

