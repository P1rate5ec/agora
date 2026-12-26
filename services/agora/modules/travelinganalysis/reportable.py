"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import AnalysisDataset, AnalysisPackage

SURFACES = [
    Surface("dataset", "Dataset for visiting analyses", AnalysisDataset, text=("title", "description", "files"), wipe=("title", "description")),
    Surface("package", "Visiting analysis", AnalysisPackage, author="requester_id",
            text=("title", "description", "manifest", "code_files", "review_note"), wipe=("title", "description", "review_note"),
            other={"data_ref": "an id"}),
]
NOT_SHOWN = {
    "travelinganalysis_results": "tables of numbers, checked before they leave", "travelinganalysis_audit": "the analysis' own log",
}
