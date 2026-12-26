"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import BvStudy

SURFACES = [
    Surface("study", "Blind validation study", BvStudy, author="team_id",
            text=("title", "field", "change_request", "readings", "ended_note"), wipe=("title", "field", "change_request", "readings.note", "ended_note"),
            other={"publish_consent": "yes or no per side",
                   "commitment": "a fingerprint", "reminded_for": "the date of the last reminder"}),
]
