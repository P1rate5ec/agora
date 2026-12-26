"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from sqlalchemy import select

from agora.modules.moderation.api import Surface

from .models import PMCheckin, PMFeedback, PMInvite, PMPilot

SURFACES = [
    Surface("pilot", "Pilot", PMPilot, author="maker_id",
            text=("title", "tool_description", "field", "method", "requirements", "time_needed", "offers", "data_terms"),
            wipe=("title", "tool_description", "field", "method", "requirements", "time_needed", "offers.support", "data_terms.where_data_stays")),
    Surface("checkin", "Pilot check-in", PMCheckin, text=("note",), author="author_id",
            within=("pilot", lambda p: PMCheckin.invite_id.in_(select(PMInvite.id).where(PMInvite.pilot_id == p.id)))),
    Surface("feedback", "Pilot feedback", PMFeedback, text=("blockers", "comments", "verdict_text"), author="author_id",
            within=("pilot", lambda p: PMFeedback.invite_id.in_(select(PMInvite.id).where(PMInvite.pilot_id == p.id)))),
]
NOT_SHOWN = {"pilotmatch_invites": "the terms of the pilot as they were when accepted"}
