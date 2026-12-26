"""Request bodies of the escrow routes."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from agora.fieldlimits import CODE, HASH, ID, ITEMS, LINE, ROWS, TEXT, Text


class MilestoneIn(BaseModel):
    amount_minor: int = Field(gt=0, le=10**15)
    description: str = Field("", max_length=TEXT)
    condition: str = Field("both_sign_off", max_length=TEXT)
    params: dict = Field(default_factory=dict)
    deadline: datetime | None = None


class DealIn(BaseModel):
    seller_id: str = Field(max_length=ID)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field("", max_length=TEXT)
    purpose: str = Field("other", max_length=TEXT)
    currency: str = Field("USD", max_length=CODE)
    rail: str = Field("card", max_length=CODE)
    buyer_id: str | None = Field(None, max_length=ID)
    buyer_group_id: str | None = Field(None, max_length=ID)
    fee_bps: int | None = None
    network: str | None = Field(None, max_length=TEXT)
    milestones: list[MilestoneIn] = Field(min_length=1, max_length=ITEMS)
    card: dict | None = None
    arbiter_id: str | None = Field(None, max_length=ID)


class CardIn(BaseModel):
    deliverable: str | None = Field(None, max_length=TEXT)
    check: dict | None = None
    licence: dict | None = None
    review_window_hours: int | None = None
    delivery_deadline: datetime | None = None
    grace_hours: int | None = None
    expertise: list[Text] | None = Field(None, max_length=ITEMS)


class ArbiterIn(BaseModel):
    arbiter_id: str = Field(max_length=ID)


class ArbiterRespondIn(BaseModel):
    accept: bool
    pubkey: str | None = Field(None, max_length=HASH)


class ArbiterDecisionIn(BaseModel):
    """Exactly three possible outcomes; any other field (a destination, an address) is rejected."""

    model_config = ConfigDict(extra="forbid")
    outcome: Literal["pay_seller", "refund_buyer", "split"]
    buyer_bps: int | None = Field(default=None, ge=0, le=10_000)


class PubkeyIn(BaseModel):
    pubkey: str = Field(max_length=HASH)
    payout_address: str | None = Field(default=None, max_length=100)


class SellerAccountIn(BaseModel):
    country: str = Field(default="CA", min_length=2, max_length=2)
    # the seller's own page; the partner sends the seller's browser back to it
    return_url: str = Field(max_length=500, pattern=r"^https?://[^\s]+$")
    refresh_url: str = Field(max_length=500, pattern=r"^https?://[^\s]+$")


class CosignIn(BaseModel):
    psbt: str | None = Field(default=None, max_length=200_000)  # base64 PSBT signed by the caller's own wallet


class SignIn(BaseModel):
    terms_digest: str | None = Field(None, max_length=64)  # the version of the terms the signer's screen showed


class CancelIn(BaseModel):
    reason: str = Field("", max_length=500)


class TermsIn(BaseModel):
    """Only what changes. `milestones`, when given, are ALL steps."""

    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(None, min_length=1, max_length=200)
    description: str | None = Field(None, max_length=TEXT)
    purpose: str | None = Field(None, max_length=32)
    currency: str | None = Field(None, max_length=CODE)
    card: CardIn | None = None
    milestones: list[MilestoneIn] | None = Field(None, min_length=1, max_length=50)


class ChangesIn(BaseModel):
    note: str = Field(min_length=1, max_length=2000)


class OfferIn(BaseModel):
    buyer_bps: int = Field(ge=0, le=10_000)
    note: str = Field("", max_length=1000)


class OfferAnswerIn(BaseModel):
    offer_id: str = Field(max_length=ID)


class PayoutAddressIn(BaseModel):
    payout_address: str = Field(min_length=1, max_length=100)


class StrikeIn(BaseModel):
    candidate_id: str = Field(max_length=ID)


class FundIn(BaseModel):
    vote_id: str | None = Field(None, max_length=ID)
    client: str | None = Field(None, max_length=TEXT)


class DeliverIn(BaseModel):
    file_hashes: list[Text] = Field(default_factory=list, max_length=ROWS)
    seal_id: str | None = Field(None, max_length=ID)
    note: str = Field("", max_length=LINE)


class DisputeIn(BaseModel):
    statement: str = Field(min_length=1, max_length=5000)
    file_hashes: list[Text] = Field(default_factory=list, max_length=200)
