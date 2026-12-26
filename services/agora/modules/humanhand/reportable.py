"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import HHAIUse, HHEntry, HHRecord

SURFACES = [
    Surface("record", "Human Hand record", HHRecord, text=("title",),
            other={"canonical": "the signed text, kept so that the signature can still be checked", "openings": "part of the signed text",
                   "signature": "a signature"}),
    Surface("entry", "Entry in a Human Hand record", HHEntry, text=("summary", "evidence", "dispute_note"), author="added_by"),
    Surface("ai_use", "AI use in a Human Hand record", HHAIUse, text=("agent_or_model", "tasks"), author="added_by",
            other={"detail": "counts"}),
]
