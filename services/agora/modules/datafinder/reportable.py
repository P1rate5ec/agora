"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import DataCard, DataRequest

SURFACES = [
    Surface("card", "Data card", DataCard, text=("modality", "organism", "conditions"),
            within=("request", "id", "card_id")),
    Surface("request", "Request for data", DataRequest, text=("message",), author="searcher_id", anonymous=True),
]
NOT_SHOWN = {"datafinder_searches": "only the person who searched sees it"}
