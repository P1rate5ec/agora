"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import Card, DataSource, Engagement, EvalLink, Handover, HistoryEntry, Lab, LabStaff

SURFACES = [
    Surface("lab", "Fine-tuning lab", Lab, text=("name", "field", "description")),
    Surface("engagement", "Lab project", Engagement, author="requested_by",
            text=("goal", "base_model", "plan_note", "plan_spec", "milestones", "end_reason", "acceptance_note"),
            wipe=("goal", "plan_note", "milestones.title", "end_reason", "acceptance_note"),
            stays={"base_model": "from the list of starting models once a plan exists", "plan_spec": "checked training settings"},
            other={"acceptance_exam_items": "ids and numbers"}),
    Surface("source", "Lab data source", DataSource, text=("descriptor", "licence", "licence_note", "consent"),
            wipe=("descriptor", "licence_note", "consent.basis"), stays={"licence": "from a fixed list"}, author="added_by"),
    Surface("card", "Dataset or model card", Card, text=("content",), wipe=("content",), author="author_id"),
    Surface("test_note", "Note on a test result", EvalLink, text=("answer_note",), author="answered_by",
            within=("engagement", "engagement_id")),
    Surface("handover", "Lab handover note", Handover, text=("note",), author="recorded_by", other={"owners": "ids and shares"},
            within=("engagement", "engagement_id")),
    Surface("event", "Note in a lab project's history", HistoryEntry, text=("note",), author="actor_id",
            within=("engagement", "engagement_id")),
    Surface("staff_title", "Lab staff title", LabStaff, text=("title",), author="user_id",
            within=("lab", "lab_id")),
]
NOT_SHOWN = {"ftlabs_jobs": "settings and results of a training run"}
