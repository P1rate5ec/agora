"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.modules.moderation.api import Surface

from .models import Persona, Profile


def _changed(db: Session, row: Any) -> None:
    from agora.core import events

    from . import mirror

    mirror.enqueue(db, row.user_id)
    events.publish(db, "profile.updated", {"user_id": row.user_id})


def _renamed(db: Session, row: Any) -> None:
    from agora.core.models import User

    if (user := db.get(User, row.user_id)) is not None and row.display_name.strip():
        user.display_name = row.display_name.strip()
    _changed(db, row)


SURFACES = [
    Surface("profile", "Profile", Profile, author="user_id", by="user_id", after=_changed,
            text=("bio", "fields", "methods", "topics", "goals", "open_questions", "availability", "links"),
            wipe=("bio", "fields", "methods", "topics", "goals", "open_questions", "availability", "links"),
            other={"languages": "from a list", "visibility": "settings", "agent_shareable": "settings", "onboarding": "settings",
                   "timezone": "from a list"}),
    Surface("name", "Member's name", Profile, text=("display_name",), author="user_id", by="user_id", after=_renamed, blank="Member",
            within=("profile", "user_id", "user_id")),
    Surface("pen_name", "Pen name", Persona, text=("pen_name",), author="user_id", by="user_id", anonymous=True,
            other={"show_badges": "from a fixed list"}),
]
