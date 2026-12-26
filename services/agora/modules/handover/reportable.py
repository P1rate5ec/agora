"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import HandoverAgreement, HandoverInterview, HandoverMatch, HandoverProject

SURFACES = [
    Surface("project", "Unfinished project", HandoverProject, text=("title", "summary", "skills", "credit_offered")),
    Surface("document", "Handover document", HandoverInterview, text=("filed_text",), author="leaver_id",
            other={"turns": "only the person leaving sees their answers", "saved_answer": "only the person leaving",
                   "draft": "only the person leaving"}),
    Surface("terms", "Terms for finishing a project", HandoverMatch, text=("terms",), author="proposed_by",
            within=("agreement", "id", "match_id")),
    Surface("agreement", "Agreement to finish a project", HandoverAgreement, text=("terms",), author="proposed_by"),
]
NOT_SHOWN = {"handover_versions": "drafts only the person leaving sees"}
