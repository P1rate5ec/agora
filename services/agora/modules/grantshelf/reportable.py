"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import GrantApplication, GrantLoan

SURFACES = [
    Surface("application", "Grant on the shelf", GrantApplication, text=("funder", "scheme", "field", "score_band"),
            author="lender_id", other={"audience": "who may ask"}),
    Surface("loan", "Request to read a grant", GrantLoan, text=("message", "thanks_note"), author="borrower_id",
            other={"borrower_card": "fields taken from the profile",
                   "borrower_fingerprint": "a fingerprint"}),
]
NOT_SHOWN = {"grantshelf_docs": "encrypted on the lender's device: Agora cannot read it; the shelf entry is reported instead"}
