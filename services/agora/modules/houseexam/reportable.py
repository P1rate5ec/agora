"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import Endpoint, Exam, ExamRun

SURFACES = [
    Surface("exam", "House exam", Exam, text=("title", "current_model"), other={"canary": "a code Agora makes",
            "approved_providers": "from a fixed list"}),
    Surface("endpoint", "Exam model address", Endpoint, text=("label", "base_url", "model"),
            within=("exam", "group_id", "group_id"),
            other={"secret_env": "the name of a setting", "secret": "an encrypted key"}),
    Surface("run", "Exam run", ExamRun, text=("model_label", "provider", "note"), author="consent_by",
            other={"consent": "who agreed and when", "results": "scores", "plan": "ids"},
            within=("exam", "exam_id")),
]
NOT_SHOWN = {
    "houseexam_items": "the questions are encrypted in the group's own store; the exam is reported instead",
    "houseexam_blobs": "encrypted", "houseexam_bundles": "ids of items",
}
