"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.modules.moderation.api import Surface

from .models import LtpListing


def _off_sale(db: Session, row: Any, reason: str) -> None:
    row.state = "withdrawn"


SURFACES = [
    Surface("listing", "Listing for sale", LtpListing, text=("title", "descriptor", "assertions"), author="seller_id",
            aliases=("lookthenpay",), hide=_off_sale, keep=("state",), other={"search_text": "the same words, for search"}),
]
NOT_SHOWN = {"lookthenpay_purchases": "the terms as they were when bought, between the two people in it"}
