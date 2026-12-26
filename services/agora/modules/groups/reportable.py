"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core import events
from agora.core.models import Group
from agora.modules.moderation.api import Surface

from .models import GroupJoinRequest


def _changed(db: Session, group: Any) -> None:
    events.publish(db, "group.updated", {"group_id": group.id})


SURFACES = [
    Surface("group", "Group", Group, text=("name", "description"), after=_changed, other={"meta": "settings"}),
    Surface("join_note", "Note to join a group", GroupJoinRequest, text=("note",), author="user_id"),
]
