"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.modules.moderation.api import Surface, Waiting

from .models import PAClaim, PACredit, PAProfile, PARequest, PASubmission


def _requester(db: Session, row: Any) -> str | None:
    r = db.get(PARequest, row.request_id)
    return r.requester_id if r is not None else None


SURFACES = [
    Surface("profile", "Pro-Am profile", PAProfile, text=("bio", "skills", "equipment"), author="user_id", by="user_id"),
    Surface("request", "Pro-Am request", PARequest, author="requester_id", aliases=("proam_request",),
            text=("title", "specs", "safety_notes", "required_equipment", "required_skills", "data_format"),
            wipe=("title", "specs", "safety_notes", "required_equipment", "required_skills"),
            stays={"data_format": "names and types of the columns, needed to check what was sent"},
            other={"review_reasons": "Agora's own codes", "review_note": "written by staff"}),
    Surface("offer", "Offer to help with a request", PAClaim, text=("note",), author="user_id"),
    Surface("submission", "Data sent for a request", PASubmission, text=("notes", "links", "metadata_"),
            wipe=("notes", "links", "metadata_"), author="user_id"),
    Surface("review", "Answer to data sent for a request", PASubmission, text=("review_note",), author=_requester,
            within=("submission", "id")),
    Surface("credit", "Credit for a request", PACredit, text=("title", "note"),
            author=_requester,
            within=("submission", "request_id", "request_id")),
]
WAITING = [Waiting("Pro-Am requests to review", PARequest, lambda: [PARequest.status == "pending_review"])]
