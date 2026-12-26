"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import MakingofStory

SURFACES = [
    Surface("story", "Making-of story", MakingofStory, text=("title", "claims", "timeline", "declined"),
            other={"rejected_claims": "the writer's own discarded drafts", "required_approvers": "ids", "approvals": "ids",
                   "status_ids": "ids of posts, reported as posts", "meta": "Agora's own notes"}),
]
