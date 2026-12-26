"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.modules.moderation.api import Surface

from .models import MHLab, MHStudy, MHSubmission


def _rep(db: Session, sub: Any) -> str | None:
    lab = db.get(MHLab, sub.lab_id)
    return lab.rep_user_id if lab is not None else None


SURFACES = [
    Surface("study", "Many Hands study", MHStudy, author="proposer_id",
            text=("title", "summary", "protocol", "materials", "authorship_terms", "frozen_terms", "cancelled_reason"),
            other={"required_methods": "from the list of methods", "data_schema": "names and types of columns",
                   "problems": "Agora's own words", "pooled": "numbers",
                   "authorship_rule": "from a fixed list"}),
    Surface("lab", "Lab in a study", MHLab, text=("lab_name", "signed_name", "dropped_reason", "ethics_ref"), author="rep_user_id",
            within=("study", "study_id")),
    Surface("submission", "Data sent to a study", MHSubmission, text=("deviations", "rows"), wipe=("deviations",), stays={"rows": "the data, in the columns the labs agreed on"}, author=_rep,
            within=("study", "study_id")),
]
NOT_SHOWN = {
    "manyhands_protocol_versions": "the frozen protocol, kept to check that nobody changed it; the study is reported",
    "manyhands_invites": "why Agora suggested the study, in Agora's words",
}
