"""Escrow tables. Agora stores deal state, evidence hashes and PUBLIC keys only; never funds, never private keys."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin


class EscrowDeal(IdMixin, TimestampMixin, Base):
    __tablename__ = "escrow_deals"
    # a passed `escrow_fund` group vote funds exactly one deal (Kimi C2): single use enforced by the database
    __table_args__ = (UniqueConstraint("group_vote_id", name="uq_escrow_deal_group_vote"),)

    created_by: Mapped[str] = mapped_column(String(64), index=True)
    buyer_id: Mapped[str | None] = mapped_column(String(64), index=True)  # a user, or the acting admin of a group
    buyer_group_id: Mapped[str | None] = mapped_column(String(64), index=True)
    seller_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    purpose: Mapped[str] = mapped_column(String(32), default="other")
    rail: Mapped[str] = mapped_column(String(16), default="card")  # card | crypto
    currency: Mapped[str] = mapped_column(String(8), default="USD")
    total_minor: Mapped[int] = mapped_column(BigInteger)
    fee_bps: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(24), default="draft", index=True)
    buyer_signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    seller_signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # card rail
    provider: Mapped[str | None] = mapped_column(String(32))
    hold_ref: Mapped[str | None] = mapped_column(String(128), index=True)
    seller_account: Mapped[str | None] = mapped_column(String(128), index=True)  # partner's connected-account id
    # crypto rail (public data only)
    network: Mapped[str | None] = mapped_column(String(16))
    buyer_pubkey: Mapped[str | None] = mapped_column(String(66))
    seller_pubkey: Mapped[str | None] = mapped_column(String(66))
    agora_pubkey: Mapped[str | None] = mapped_column(String(66))
    agora_key_ref: Mapped[str | None] = mapped_column(String(200))  # KMS/HSM reference, never key material
    witness_script: Mapped[str | None] = mapped_column(Text)
    address: Mapped[str | None] = mapped_column(String(100))
    descriptor: Mapped[str | None] = mapped_column(Text)
    # disputes / compliance
    dispute_id: Mapped[str | None] = mapped_column(String(64), index=True)
    group_vote_id: Mapped[str | None] = mapped_column(String(64))
    arbiter_id: Mapped[str | None] = mapped_column(String(64), index=True)  # last nominated arbiter (meta has status)
    kyc_cleared: Mapped[bool] = mapped_column(Boolean, default=False)
    outcome: Mapped[str | None] = mapped_column(String(24))
    meta: Mapped[dict] = mapped_column(JSONType, default=dict)


class EscrowMilestone(IdMixin, TimestampMixin, Base):
    __tablename__ = "escrow_milestones"

    deal_id: Mapped[str] = mapped_column(ForeignKey("escrow_deals.id"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    description: Mapped[str] = mapped_column(Text, default="")
    condition: Mapped[str] = mapped_column(String(24), default="both_sign_off")
    condition_params: Mapped[dict] = mapped_column(JSONType, default=dict)
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    state: Mapped[str] = mapped_column(String(24), default="pending")
    evidence: Mapped[dict] = mapped_column(JSONType, default=dict)
    payout: Mapped[dict] = mapped_column(JSONType, default=dict)


class EscrowEvent(IdMixin, TimestampMixin, Base):
    """Append-only audit trail; `idem_key` makes each transition idempotent."""

    __tablename__ = "escrow_events"
    __table_args__ = (UniqueConstraint("deal_id", "idem_key", name="uq_escrow_event_idem"),)

    deal_id: Mapped[str] = mapped_column(String(64), index=True)
    actor_id: Mapped[str | None] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(40))
    from_state: Mapped[str | None] = mapped_column(String(24))
    to_state: Mapped[str | None] = mapped_column(String(24))
    idem_key: Mapped[str | None] = mapped_column(String(128))
    data: Mapped[dict] = mapped_column(JSONType, default=dict)


class EscrowDispute(IdMixin, TimestampMixin, Base):
    """Local fallback when the governance module is unavailable."""

    __tablename__ = "escrow_disputes"

    deal_id: Mapped[str] = mapped_column(String(64), index=True)
    opened_by: Mapped[str] = mapped_column(String(64))
    statement: Mapped[str] = mapped_column(Text, default="")
    mediator_id: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="open")
    resolution: Mapped[dict] = mapped_column(JSONType, default=dict)


class EscrowDisputeNote(IdMixin, TimestampMixin, Base):
    """What each side says in a dispute (the first note is the opening statement) and the fingerprints of files they
    rely on. Read by both sides and whoever decides; never by staff lists, never in logs."""

    __tablename__ = "escrow_dispute_notes"

    deal_id: Mapped[str] = mapped_column(String(64), index=True)
    dispute_id: Mapped[str] = mapped_column(String(64), index=True)
    author_id: Mapped[str] = mapped_column(String(64), index=True)
    role: Mapped[str] = mapped_column(String(16))
    text: Mapped[str] = mapped_column(Text, default="")
    file_hashes: Mapped[list] = mapped_column(JSONType, default=list)


class EscrowSpend(IdMixin, TimestampMixin, Base):
    """A Bitcoin payment out of a deal's 2-of-3 address: the PSBT and the signatures collected so far (spends.py).
    Public data only. status: pending -> broadcast -> confirmed, or superseded (a later decision replaced it)."""

    __tablename__ = "escrow_spends"

    deal_id: Mapped[str] = mapped_column(String(64), index=True)
    milestone_ids: Mapped[list] = mapped_column(JSONType, default=list)  # empty: a leftover sent back to the buyer
    outcome: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    txid: Mapped[str | None] = mapped_column(String(80))
    data: Mapped[dict] = mapped_column(JSONType, default=dict)


class EscrowFee(IdMixin, TimestampMixin, Base):
    """Agora's fee on one accepted step of a card deal (fees.py). One line per step, whatever happens to the payout.
    status: due -> invoiced -> paid | waived; collected (split off by the partner); void (the payout came back);
    credit (paid by the seller, then the buyer's bank took the money back) -> settled."""

    __tablename__ = "escrow_fees"

    deal_id: Mapped[str] = mapped_column(String(64), index=True)
    milestone_id: Mapped[str] = mapped_column(String(64), unique=True)
    seller_id: Mapped[str] = mapped_column(String(64), index=True)
    currency: Mapped[str] = mapped_column(String(8))
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    mode: Mapped[str] = mapped_column(String(16), default="invoice")  # invoice | application
    status: Mapped[str] = mapped_column(String(16), default="due", index=True)
    invoice_ref: Mapped[str] = mapped_column(String(64), default="")
    note: Mapped[str] = mapped_column(String(500), default="")
    changed_by: Mapped[str | None] = mapped_column(String(64))
    changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EscrowReturn(IdMixin, TimestampMixin, Base):
    """A card payment (or a part of it) that goes back to the buyer without being a step of the deal (returns.py).
    status: ordered -> sent (the partner took it) -> paid; failed (staff decide) -> again (a new row) | settled."""

    __tablename__ = "escrow_returns"

    deal_id: Mapped[str] = mapped_column(String(64), index=True)
    key: Mapped[str] = mapped_column(String(200), unique=True)  # server-only idempotency key sent to the partner
    hold_ref: Mapped[str] = mapped_column(String(128))
    account: Mapped[str] = mapped_column(String(128), default="")
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(8))
    provider_ref: Mapped[str | None] = mapped_column(String(128), index=True)
    status: Mapped[str] = mapped_column(String(16), default="ordered", index=True)
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    note: Mapped[str] = mapped_column(String(500), default="")
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EscrowPayout(IdMixin, TimestampMixin, Base):
    """One money movement of a milestone settlement (Kimi C3/C4): a partner payout/refund (card) or an internal
    ledger transfer (group wallet). A partner call is only `pending` until the partner confirms it.

    status: requested (claimed, not sent) -> sending (committed just before the partner call) -> pending (partner accepted, unconfirmed) -> paid | failed;
            paid -> reversed (a confirmed payout that the bank later returned);
            cancelled (never sent: the buyer's bank gave the money back first). Ledger transfers are paid at once."""

    __tablename__ = "escrow_payouts"

    deal_id: Mapped[str] = mapped_column(String(64), index=True)
    milestone_id: Mapped[str] = mapped_column(String(64), index=True)
    rail: Mapped[str] = mapped_column(String(16))  # card | group_wallet
    op: Mapped[str] = mapped_column(String(16))  # release | refund | fee_refund (fees.py)
    key: Mapped[str] = mapped_column(String(160), unique=True)  # server-only idempotency key sent to the partner
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    fee_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    currency: Mapped[str] = mapped_column(String(8))
    destination: Mapped[str] = mapped_column(String(128), default="")  # connected account / wallet id
    ref_name: Mapped[str] = mapped_column(String(16), default="ref")
    provider_ref: Mapped[str | None] = mapped_column(String(128), index=True)
    status: Mapped[str] = mapped_column(String(16), default="requested", index=True)
    provider_status: Mapped[str | None] = mapped_column(String(32))
    last_event_id: Mapped[str | None] = mapped_column(String(128))
    last_error: Mapped[str | None] = mapped_column(String(200))
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # set when the row goes `sending` (committed before the partner call; see payoutsend.py)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
