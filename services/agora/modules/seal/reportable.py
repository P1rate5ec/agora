"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import Seal

SURFACES = [
    Surface("seal", "Seal", Seal, text=("meta",), wipe=("meta",), author="owner_id",
            other={"release_policy": "a rule from a fixed list", "approvals": "ids",
                   "salt_sealed": "a key"}),
]
NOT_SHOWN = {"seal_proofs": "answers of the time services"}
