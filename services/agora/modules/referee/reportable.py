"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import RefereeSession

SURFACES = [
    Surface("session", "Referee question", RefereeSession, text=("purpose", "questions"), author="proposed_by",
            other={"approvals": "ids", "answers": "yes, no or a number"}),
]
NOT_SHOWN = {"referee_secrets": "encrypted; nobody ever reads it", "referee_audit": "the session's own log"}
