"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.modules.moderation.api import Surface

from .models import SSRevocation, SSSkill, SSVersion


def _skill_author(db: Session, v: Any) -> str | None:
    skill = db.get(SSSkill, v.skill_id)
    return skill.author_id if skill is not None else None


def _withdraw(db: Session, v: Any, reason: str) -> None:
    from . import revocations

    revocations.withdraw(db, v, "staff", "", reason)  # everyone who installed it is told


SURFACES = [
    Surface("skill", "Skill name", SSSkill, text=("name",), author="author_id",
            within=("version", "id", "skill_id")),
    Surface("version", "Skill", SSVersion, text=("description", "content"), author=_skill_author, hide=_withdraw, final=True,
            other={"scan": "worked out by Agora", "test_results": "worked out by Agora", "recheck_results": "worked out by Agora"}),
    Surface("withdrawal", "Reason a skill was withdrawn", SSRevocation, text=("reason",), author="revoked_by",
            within=("version", "version_id")),
]
NOT_SHOWN = {"signedskills_keys": "keys", "signedskills_signatures": "signatures"}
