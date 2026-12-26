"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface, Waiting

from .models import Bot, SkillEntry, SkillSwap

SURFACES = [
    Surface("bot", "Bot", Bot, text=("name", "description", "commands"), author="owner_user_id",
            other={"webhook_url": "only its owner sees the address"}),
    Surface("skill", "Skill swap offer", SkillEntry, text=("skill",), author="user_id"),
    Surface("swap", "Skill swap", SkillSwap, text=("skill",), author="teacher_id"),
]
NOT_SHOWN = {
    "bots_installs": "settings of a bot in a group; what the bot says is a chat message",
    "bots_dms": "chat ids",
    "bots_deliveries": "messages on their way to a bot, encrypted",
}
WAITING = [Waiting("Public bots nobody looked at yet", Bot, lambda: [Bot.kind == "third_party", Bot.is_public.is_(True),
                                                                      Bot.status == "active", Bot.review_state == "not_checked"])]
