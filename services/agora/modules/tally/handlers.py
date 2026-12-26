from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core import groups as core_groups
from agora.core.events import subscribe

from . import lifecycle


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    if payload.get("user_id"):
        lifecycle.delete_user_data(db, payload["user_id"])


@subscribe("user.banned")
def on_user_banned(db: Session, payload: dict[str, Any]) -> None:
    if payload.get("user_id"):
        lifecycle.end_questions_of(db, payload["user_id"])


@subscribe("group.archived")
def on_group_archived(db: Session, payload: dict[str, Any]) -> None:
    lifecycle.group_closed(db, payload["group_id"])


@subscribe("group.member_left")
def on_member_left(db: Session, payload: dict[str, Any]) -> None:
    lifecycle.member_left(db, payload["group_id"])


@subscribe("group.ai_policy_changed")
def on_ai_policy(db: Session, payload: dict[str, Any]) -> None:
    if core_groups.get_group(db, payload["group_id"]).ai_policy == "humans_only":
        lifecycle.ai_turned_off(db, payload["group_id"])
