"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.models import User
from agora.modules.moderation.api import Surface

from .models import PassportTest, StandingTerms


def _owner(db: Session, t: Any) -> str | None:
    agent = db.get(User, t.agent_id)
    return agent.owner_user_id if agent is not None else None


SURFACES = [
    Surface("terms", "Standing terms", StandingTerms, text=("offers",), author="published_by"),
    Surface("test", "Test on an agent passport", PassportTest, text=("name", "evidence_ref"), author=_owner,
            other={"result": "a score", "agent_version": "a version number"}),
]
NOT_SHOWN = {"passport_allowances": "the owner's own limits",
    "passport_spends": "amounts, only the owner sees them",
}
