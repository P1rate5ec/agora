"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import ConnectRequest, FitRating

SURFACES = [
    Surface("request", "Connect request", ConnectRequest, text=("note",), author="from_user_id",
            other={"decline_note": "its own entry below"}),
    Surface("answer", "Answer to a connect request", ConnectRequest, text=("decline_note",), author="to_user_id",
            other={"note": "its own entry above"},
            within=("request", "id")),
    Surface("rating", "Note after a meeting", FitRating, text=("note",), author="rater_id"),
]
NOT_SHOWN = {"requests_interviews": "times, ids and a meeting address made by Agora"}
