"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import Answer, Escalation, Expert

SURFACES = [
    Surface("question", "Second Opinion question", Escalation, text=("question", "teaser", "decision_reason"), author="requester_id",
            anonymous=True, aliases=("secondopinion",), other={"exclude_institutions": "only used to choose who is asked",
                                                              "context_id": "an id"}),
    Surface("answer", "Second Opinion answer", Answer, text=("text", "references"), author="responder_id"),
    Surface("expert", "Expert card", Expert, text=("fields", "availability_note", "institution"), author="user_id",
            other={"evidence": "worked out by Agora"}),
]
NOT_SHOWN = {"secondopinion_audit": "the question's own log", "secondopinion_candidates": "why someone was asked: codes"}
