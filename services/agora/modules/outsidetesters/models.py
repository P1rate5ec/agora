from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, EmbeddingType, IdMixin, JSONType, TimestampMixin

When = DateTime(timezone=True)


class Programme(IdMixin, TimestampMixin, Base):
    __tablename__ = "outsidetesters_programmes"
    owner_group_id: Mapped[str] = mapped_column(String(64), index=True)
    created_by: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(200))
    model_label: Mapped[str] = mapped_column(String(200))
    domain: Mapped[str] = mapped_column(String(40))
    field: Mapped[str] = mapped_column(String(80))
    scope: Mapped[str] = mapped_column(Text)
    rules: Mapped[str] = mapped_column(Text)
    finding_definition: Mapped[str] = mapped_column(Text)
    bounty_table: Mapped[dict] = mapped_column(JSONType, default=dict)  # severity -> amount_minor; {} = unpaid
    currency: Mapped[str] = mapped_column(String(8), default="USD")
    arbiter_id: Mapped[str] = mapped_column(String(64), index=True)
    arbiter_status: Mapped[str] = mapped_column(String(16), default="nominated", server_default="nominated")
    # nominated | accepted | declined | resigned | gone
    disclosure_days: Mapped[int] = mapped_column(Integer, default=90)
    triage_days: Mapped[int] = mapped_column(Integer, default=14, server_default="14")
    status: Mapped[str] = mapped_column(String(20), default="awaiting_arbiter")  # awaiting_arbiter | open | closed
    closed_at: Mapped[datetime | None] = mapped_column(When, nullable=True)
    # The system under test: a small program kept sealed (server-encrypted) and only ever run in the sealed room.
    target_seal_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    target_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    target_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    target_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class Enrollment(IdMixin, TimestampMixin, Base):
    __tablename__ = "outsidetesters_enrollments"
    __table_args__ = (UniqueConstraint("programme_id", "tester_id", name="uq_outsidetesters_enrollment"),)
    programme_id: Mapped[str] = mapped_column(String(64), index=True)
    tester_id: Mapped[str] = mapped_column(String(64), index=True)
    evidence: Mapped[list] = mapped_column(JSONType, default=list)
    agreed_rules_at: Mapped[datetime] = mapped_column(When)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    # pending -> approved | rejected | withdrawn ; approved -> withdrawn | revoked ; withdrawn -> pending (asks again)
    note: Mapped[str] = mapped_column(Text, default="", server_default="")  # the owner's reason when it says no
    decided_at: Mapped[datetime | None] = mapped_column(When, nullable=True)


class RoomSession(IdMixin, TimestampMixin, Base):
    __tablename__ = "outsidetesters_sessions"
    programme_id: Mapped[str] = mapped_column(String(64), index=True)
    tester_id: Mapped[str] = mapped_column(String(64), index=True)
    room_ref: Mapped[str] = mapped_column(String(120), default="")  # hash of the target version this session tests
    status: Mapped[str] = mapped_column(String(16), default="open")  # open | closed | expired
    real: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")  # ran in a real sealed room
    probes: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    expires_at: Mapped[datetime | None] = mapped_column(When, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(When, nullable=True)


class Probe(IdMixin, TimestampMixin, Base):
    """One question put to the system: hashes only, so a finding can later prove what the system answered."""

    __tablename__ = "outsidetesters_probes"
    session_id: Mapped[str] = mapped_column(String(64), index=True)
    programme_id: Mapped[str] = mapped_column(String(64), index=True)
    tester_id: Mapped[str] = mapped_column(String(64), index=True)
    target_sha256: Mapped[str] = mapped_column(String(64))
    input_sha256: Mapped[str] = mapped_column(String(64))
    output_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16))  # answered | no_answer | withheld | practice
    real: Mapped[bool] = mapped_column(Boolean, default=False)


class Finding(IdMixin, TimestampMixin, Base):
    __tablename__ = "outsidetesters_findings"
    programme_id: Mapped[str] = mapped_column(String(64), index=True)
    tester_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    severity_claimed: Mapped[str] = mapped_column(String(16))
    severity_final: Mapped[str | None] = mapped_column(String(16), nullable=True)
    sha256: Mapped[str] = mapped_column(String(64))
    seal_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    embedding: Mapped[list | None] = mapped_column(EmbeddingType(256), nullable=True)
    evidence: Mapped[list] = mapped_column(JSONType, default=list, server_default="[]")  # [{probe_id,input,output,real}]
    # Looks like this earlier finding: shown to the owner only, never to the tester (it would tell them it was found).
    suggested_duplicate_of: Mapped[str | None] = mapped_column(String(64), nullable=True)
    duplicate_of: Mapped[str | None] = mapped_column(String(64), nullable=True)  # the owner's decision
    # submitted -> accepted | rejected | duplicate | withdrawn ; -> disputed -> accepted | rejected (arbiter)
    status: Mapped[str] = mapped_column(String(16), default="submitted")
    triage_due_at: Mapped[datetime | None] = mapped_column(When, nullable=True)
    triage_note: Mapped[str] = mapped_column(Text, default="", server_default="")
    triaged_at: Mapped[datetime | None] = mapped_column(When, nullable=True)
    dispute_id: Mapped[str | None] = mapped_column(String(64), nullable=True)  # governance disputes before 2026-12-25
    dispute_kind: Mapped[str | None] = mapped_column(String(16), nullable=True)  # decision | severity | silence
    dispute_statement: Mapped[str] = mapped_column(Text, default="", server_default="")
    disputed_at: Mapped[datetime | None] = mapped_column(When, nullable=True)
    dispute_due_at: Mapped[datetime | None] = mapped_column(When, nullable=True)
    arbiter_note: Mapped[str] = mapped_column(Text, default="", server_default="")
    decided_at: Mapped[datetime | None] = mapped_column(When, nullable=True)  # the arbiter's decision; final
    accepted_at: Mapped[datetime | None] = mapped_column(When, nullable=True)
    disclose_at: Mapped[datetime | None] = mapped_column(When, nullable=True)  # set when submitted, never moved later
    details_public: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    payout_minor: Mapped[int] = mapped_column(Integer, default=0)
    payout_state: Mapped[str] = mapped_column(String(16), default="none", server_default="none")
    # none (no bounty) | deal (a payment agreement exists on the escrow page) | not_arranged (owed, no agreement yet)
    deal_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    extra_deal_id: Mapped[str | None] = mapped_column(String(64), nullable=True)  # the rest, when the arbiter raised it
    reminded: Mapped[str] = mapped_column(String(64), default="", server_default="")  # reminders already sent
