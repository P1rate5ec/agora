"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import AnomalyEntry

SURFACES = [
    Surface("entry", "Anomaly entry", AnomalyEntry, author="creator_id",
            text=("label", "system", "method", "quantity", "other_names", "conditions", "expected", "observed", "magnitude",
                  "free_text", "tags"),
            other={"direction": "one of a fixed list", "signature": "fingerprints, not words"}),
]
NOT_SHOWN = {"anomaly_matches": "which fields agreed; the people in it are reported from the match itself"}
