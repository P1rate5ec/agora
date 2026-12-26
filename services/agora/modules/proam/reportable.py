"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface, Waiting

from .models import PAClaim, PACredit, PAProfile, PARequest, PASubmission

SURFACES = [
    Surface("profile", "Pro-Am profile", PAProfile, text=("bio", "skills", "equipment"), author="user_id"),
    Surface("request", "Pro-Am request", PARequest, author="requester_id", aliases=("proam_request",),
            text=("title", "specs", "safety_notes", "required_equipment", "required_skills", "data_format"),
            wipe=("title", "specs", "safety_notes", "required_equipment", "required_skills"),
            other={"review_reasons": "Agora's own codes", "review_note": "written by staff"}),
    Surface("offer", "Offer to help with a request", PAClaim, text=("note",), author="user_id"),
    Surface("submission", "Data sent for a request", PASubmission, text=("notes", "links", "metadata_", "review_note"),
            wipe=("notes", "links", "metadata_"), author="user_id"),
    Surface("credit", "Credit for a request", PACredit, text=("title", "note"),
            author=lambda db, c: (r.requester_id if (r := db.get(PARequest, c.request_id)) is not None else None),
            within=("submission", "request_id", "request_id")),
]
WAITING = [Waiting("Pro-Am requests to review", PARequest, lambda: [PARequest.status == "pending_review"])]
