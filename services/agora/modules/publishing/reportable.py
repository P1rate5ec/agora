"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import (
    PubAuthor,
    PubDecision,
    PubFigure,
    PubInvitation,
    PubJournal,
    PubManuscript,
    PubResponse,
    PubReview,
    PubVersion,
)

SURFACES = [
    Surface("manuscript", "Manuscript", PubManuscript, text=("title", "abstract", "keywords", "funding", "references", "withdrawn_reason"),
            wipe=("title", "abstract", "keywords", "withdrawn_reason"), other={"doi": "a reference", "ledger_subject_id": "an id"}),
    Surface("version", "Text of a manuscript", PubVersion, text=("content", "note"), other={"doi": "a reference", "signature": "a signature"}),
    Surface("author", "Author name on a manuscript", PubAuthor, text=("name",), author="user_id", other={"roles": "from a fixed list"}),
    Surface("figure", "Figure", PubFigure, text=("filename",), author="uploaded_by"),
    Surface("invitation", "Invitation to review", PubInvitation, text=("why",), author="invited_by",
            other={"draft": "only the reviewer sees it"}),
    Surface("review", "Review", PubReview, text=("summary", "strengths", "weaknesses", "comments"), author="reviewer_id",
            anonymous=lambda r: not r.signed, other={"doi": "a reference"}),
    Surface("response", "Answer to a review", PubResponse, text=("text",), author="author_id"),
    Surface("decision", "Editor's decision", PubDecision, text=("reasoning",), author="editor_id"),
    Surface("journal", "Journal", PubJournal, text=("name", "field", "description", "policies"), wipe=("name", "description")),
]
NOT_SHOWN = {
    "publishing_badges": "worked out by Agora", "publishing_coi_log": "for the editors: written by Agora",
    "publishing_deposits": "answers of the archives", "publishing_submissions": "checks made by Agora",
}
