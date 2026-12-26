"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import Endpoint, Exam, ExamRun

SURFACES = [
    Surface("exam", "House exam", Exam, text=("title", "current_model"), other={"canary": "a code Agora makes",
            "approved_providers": "from a fixed list"}),
    Surface("endpoint", "Exam model address", Endpoint, text=("label", "base_url", "model")),
    Surface("run", "Exam run", ExamRun, text=("model_label", "provider", "note"), author="consent_by",
            other={"consent": "who agreed and when", "results": "scores", "plan": "ids"}),
]
NOT_SHOWN = {
    "houseexam_items": "the questions are encrypted in the group's own store; the exam is reported instead",
    "houseexam_blobs": "encrypted", "houseexam_bundles": "ids",
}
