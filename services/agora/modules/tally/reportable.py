"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import TallyAnswer, TallyDelivery, TallyNote, TallyQuestion

SURFACES = [
    Surface("question", "Has Anyone Tried question", TallyQuestion, text=("text", "tags"), author="asker_id", anonymous=True,
            aliases=("tally_question",), other={"shown": "numbers"}),
    Surface("answer", "Answer to Has Anyone Tried", TallyAnswer, text=("note",), author=lambda db, a: None, anonymous=True,
            within=("question", "question_id")),
    Surface("note", "Note for Has Anyone Tried", TallyNote, text=("text",)),
    Surface("draft", "AI draft for Has Anyone Tried", TallyDelivery, text=("ai_draft",), author=lambda db, d: None,
            within=("question", "question_id")),
]
NOT_SHOWN = {"tally_group_settings": "topics the group's own admins chose", "tally_group_index": "numbers"}
