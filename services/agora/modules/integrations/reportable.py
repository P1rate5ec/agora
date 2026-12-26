"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import IntegrationWork

SURFACES = [
    Surface("work", "Publication on a profile", IntegrationWork, text=("title", "abstract", "url"), author="user_id",
            other={"doi": "a reference", "external_id": "a reference", "topics": "from the source", "coauthor_keys": "ids",
                   "references": "ids"},
            within=("profile:profile", "user_id", "user_id")),
]
NOT_SHOWN = {"integrations_connections": "only the member sees their own connections"}
