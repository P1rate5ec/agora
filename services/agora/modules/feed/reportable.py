"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import FeedDeadEnd

SURFACES = [Surface("dead_end", "Dead end", FeedDeadEnd, text=("title", "body", "methods"), author="author_id")]
NOT_SHOWN = {
    "feed_posts": "a copy for search; the post itself is reported as a post and the copy follows its removal",
    "feed_foryou_snapshots": "ids of posts",
}
