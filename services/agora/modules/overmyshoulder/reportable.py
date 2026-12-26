"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import Helper, HelpRequest, Rating

SURFACES = [
    Surface("helper", "Helper card", Helper, text=("skills_text", "instruments"), author="user_id",
            other={"evidence": "titles of the member's own publications", "languages": "from a list", "windows": "times",
                   "timezone": "from a list"},
            within=("request", "user_id", "helper_id")),
    Surface("request", "Call for help", HelpRequest, text=("instrument", "problem", "instrument_tags"), author="requester_id",
            other={"languages": "from a list", "room_name": "made by Agora", "recording_consent": "yes or no", "fallback": "an id",
                   "camera_ack": "yes or no"}),
    Surface("rating", "Note after a call", Rating, text=("note",), author="rater_id",
            within=("request", "request_id")),
]
