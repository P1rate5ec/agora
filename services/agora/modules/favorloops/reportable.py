"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface, Waiting

from .models import FLItem, FLLeg, FLMessage

SURFACES = [
    Surface("item", "Favor offer or need", FLItem, text=("title", "description", "tags", "constraints"),
            wipe=("title", "description", "tags", "constraints"), author="user_id", other={"review_reasons": "Agora's own codes"},
            within=("leg", lambda leg: FLItem.id.in_([leg.offer_id, leg.need_id]))),
    Surface("leg", "Note on a favor", FLLeg, text=("note",), author="giver_id", other={"assist_error": "Agora's own words"}),
    Surface("message", "Loop message", FLMessage, text=("body",), author="user_id"),
]
WAITING = [Waiting("Favors to review", FLItem, lambda: [FLItem.status == "review"])]
