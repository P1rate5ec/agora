"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import ScoreProposal

SURFACES = [
    Surface("proposal", "Score proposal", ScoreProposal, text=("title", "metrics"), wipe=("title",), stays={"metrics": "names of the measures, needed to work out the score"}, author="proposed_by",
            other={"sheet_schema": "names of columns made from the metrics", "approvals": "ids", "manifests": "numbers", "files": "fingerprints",
                   "sheet": "numbers"}),
]
