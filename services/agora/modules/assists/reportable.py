"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import Assist

SURFACES = [
    Surface("assist", "Thank-you for help", Assist, text=("text", "link"), author="giver_id",
            other={"canonical": "the sealed copy, kept so that the date can still be proved; no screen shows it",
                   "giver_fields": "taken from the profile"}),
]
