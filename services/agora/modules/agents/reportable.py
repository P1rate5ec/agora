"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import Agent, Prescreen, Room

SURFACES = [
    Surface("agent", "AI agent", Agent, text=("name",), author="owner_user_id", by="user_id"),
    Surface("room", "AI room", Room, by="group_id", text=("question", "summary", "turns"), other={"error": "Agora's own words"}),
    Surface("prescreen", "AI pre-meeting", Prescreen, text=("turns", "report_a", "report_b"), author="user_a",
            wipe=("turns", "report_a", "report_b"), other={"error": "Agora's own words"}),
]
NOT_SHOWN = {
    "agents_approvals": "drafts only their owner sees; once sent they are an ordinary post or message",
    "agents_audit": "the owner's own log",
    "agents_briefs": "only the member it was written for sees it",
    "agents_memory": "working notes of an agent, never shown",
    "agents_settings": "the member's own settings",
    "agents_rate_hits": "counters",
    "agents_usage": "numbers, for the bill",
}
