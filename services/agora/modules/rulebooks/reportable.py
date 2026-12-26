"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import Acknowledgement, Objection, Rulebook

SURFACES = [
    Surface("objection", "Objection", Objection, text=("reason",), author="user_id"),
    Surface("acknowledgement", "Statement by an office", Acknowledgement, text=("office", "statement"), author="added_by"),
    Surface("rulebook", "Group rulebook", Rulebook, text=("params",), author="proposed_by",
            fixed="The group voted on these rules. The group can change them with a new vote; act on the account if needed.",
            within=("governance:proposal", "proposal_id")),
]
