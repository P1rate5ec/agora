"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.modules.moderation.api import Surface, Waiting

from .models import BusinessBrief, BusinessInterest, BusinessIntro, BusinessOrg, BusinessPlanRequest


def _suspend(db: Session, org: Any, reason: str) -> None:
    org.status = "suspended"


SURFACES = [
    Surface("org", "Organisation page", BusinessOrg, aliases=("business_org",), hide=_suspend, keep=("status",),
            text=("name", "tagline", "about", "website", "location", "fields", "looking_for")),
    Surface("brief", "Business brief", BusinessBrief, text=("title", "body", "fields", "compensation")),
    Surface("interest", "Answer to a brief", BusinessInterest, text=("note",), author="user_id"),
    Surface("intro", "Business introduction", BusinessIntro, text=("message",), author="sender_id"),
]
NOT_SHOWN = {"business_optins": "the member's own choices"}
WAITING = [
    Waiting("Organisations to check", BusinessOrg, lambda: [BusinessOrg.verified.is_(False), BusinessOrg.status == "active"]),
    Waiting("Plan requests", BusinessPlanRequest, lambda: [BusinessPlanRequest.status == "pending"], admin=True),
]
