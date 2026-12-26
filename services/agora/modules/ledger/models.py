"""Ledger tables: collaboration agreements (versioned, signed) and the append-only contribution ledger."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Date, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin
from agora.core.ids import utcnow


class LedgerAgreement(Base, IdMixin, TimestampMixin):
    __tablename__ = "ledger_agreements"

    group_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(300), default="Collaboration agreement")
    # draft | proposed | active | amended | ended
    status: Mapped[str] = mapped_column(String(16), default="draft")
    current_version: Mapped[int] = mapped_column(Integer, default=1)  # newest version number
    active_version: Mapped[int | None] = mapped_column(Integer, nullable=True)  # newest fully signed version
    created_by: Mapped[str] = mapped_column(String(64))
    ended_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    end_reason: Mapped[str] = mapped_column(String(1000), default="", server_default="")


class LedgerAgreementVersion(Base, IdMixin):
    __tablename__ = "ledger_agreement_versions"
    __table_args__ = (UniqueConstraint("agreement_id", "version"),)

    agreement_id: Mapped[str] = mapped_column(String(64), index=True)
    version: Mapped[int] = mapped_column(Integer)
    # draft | proposed | active | superseded | withdrawn
    status: Mapped[str] = mapped_column(String(16), default="draft")
    sections: Mapped[dict] = mapped_column(JSONType, default=dict)
    authorship_order: Mapped[list] = mapped_column(JSONType, default=list)  # user ids
    parties: Mapped[list] = mapped_column(JSONType, default=list)  # user ids who must sign
    change_note: Mapped[str] = mapped_column(String(1000), default="")
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    seal_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # The exact text that was sealed when everyone had signed: its SHA-256 is `sha256`, so anyone can check it later.
    sealed_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Why a proposed version went back to draft: {"by": user id | None, "at": iso, "reason": text}
    returned: Mapped[dict | None] = mapped_column(JSONType, nullable=True)


class LedgerSignature(Base, IdMixin):
    __tablename__ = "ledger_signatures"
    __table_args__ = (UniqueConstraint("version_id", "user_id"),)

    version_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    signed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    content_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)  # of the text this person signed


class LedgerContribution(Base, IdMixin):
    """Append-only: rows are never changed or removed; a correction is a new row with `corrects_id`. The one exception
    is account deletion, which empties the member's free text and links (the row, kind and date stay)."""

    __tablename__ = "ledger_contributions"

    group_id: Mapped[str] = mapped_column(String(64), index=True)
    subject_id: Mapped[str] = mapped_column(String(128), index=True)  # a project / paper id within the group
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    description: Mapped[str] = mapped_column(Text, default="")
    links: Mapped[list] = mapped_column(JSONType, default=list)
    hashes: Mapped[list] = mapped_column(JSONType, default=list)
    credit_roles: Mapped[list] = mapped_column(JSONType, default=list)  # optional per-entry CRediT override
    on: Mapped[date] = mapped_column(Date)
    corrects_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LedgerReview(Base, IdMixin):
    """A member's confirm / dispute of someone else's entry, or its author's "retract" (one per member per entry)."""

    __tablename__ = "ledger_reviews"
    __table_args__ = (UniqueConstraint("contribution_id", "user_id"),)

    contribution_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64))
    verdict: Mapped[str] = mapped_column(String(10))  # confirm | dispute | retract
    note: Mapped[str] = mapped_column(String(1000), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LedgerCreditMapping(Base, IdMixin):
    """Group-level override of the contribution kind -> CRediT roles mapping."""

    __tablename__ = "ledger_credit_mappings"
    __table_args__ = (UniqueConstraint("group_id", "kind"),)

    group_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    roles: Mapped[list] = mapped_column(JSONType, default=list)
