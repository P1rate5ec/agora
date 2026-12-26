"""Request bodies of the payments routes (and of the governance action that applies a voted plan change)."""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field

from agora.fieldlimits import CODE, ID, NAME

from .currencies import MAX_TOPUP_MINOR
from .ledger import MAX_AMOUNT_MINOR

Mode = Literal["single", "equal", "custom"]
Method = Literal["card", "crypto"]
Shares = Annotated[dict[Annotated[str, Field(max_length=ID)], Annotated[int, Field(strict=True)]], Field(max_length=2000)]


class CheckoutIn(BaseModel):
    amount_minor: int = Field(gt=0, le=MAX_AMOUNT_MINOR, strict=True)
    method: Method = "card"


class ContributionCheckoutIn(BaseModel):
    method: Method = "card"


class SimulateIn(BaseModel):
    outcome: Literal["paid", "expired"]


class LowBalanceIn(BaseModel):
    threshold_minor: int = Field(ge=0, le=MAX_TOPUP_MINOR * 100, strict=True)
    grace_days: int = Field(7, ge=0, le=90)


class PlanIn(BaseModel):
    mode: Mode
    monthly_amount_minor: int = Field(gt=0, le=MAX_AMOUNT_MINOR, strict=True)
    payer_user_id: str | None = Field(None, max_length=ID)
    shares_bps: Shares | None = None
    name: str = Field("Monthly contribution", max_length=NAME)
    currency: str = Field("USD", max_length=CODE)


class PlanPatch(BaseModel):
    mode: Mode | None = None
    monthly_amount_minor: int | None = Field(default=None, gt=0, le=MAX_AMOUNT_MINOR, strict=True)
    payer_user_id: str | None = Field(None, max_length=ID)
    shares_bps: Shares | None = None
    name: str | None = Field(None, max_length=NAME)
    active: bool | None = None


class ResolveIn(BaseModel):
    action: Literal["credit_reported", "dismiss", "retry", "paid_by_hand"]
    note: str = Field(min_length=5, max_length=500)


class PoolDecisionIn(BaseModel):
    approve: bool
    note: str = Field("", max_length=500)
