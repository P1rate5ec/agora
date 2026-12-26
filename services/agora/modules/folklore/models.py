"""The Folklore File tables. Submitter and reviewer ids never leave this module's service layer."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, TimestampMixin


class Statement(Base, IdMixin, TimestampMixin):
    __tablename__ = "folklore_statements"

    scope_kind: Mapped[str] = mapped_column(String(32), index=True)
    scope_name: Mapped[str] = mapped_column(String(200), index=True)  # normalised lower-case
    text: Mapped[str] = mapped_column(Text)
    submitter_id: Mapped[str] = mapped_column(String(64), index=True)
    # pending | visible | stale | hidden (reports) | taken_down | withdrawn | expired
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    confirm_count: Mapped[int] = mapped_column(Integer, default=0)  # independent, fresh confirmations (internal)
    last_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # status before reports hid it or staff took it down, so a restore does not decide anything itself
    prior_status: Mapped[str] = mapped_column(String(16), default="", server_default="")


class Review(Base, IdMixin):
    __tablename__ = "folklore_reviews"
    __table_args__ = (UniqueConstraint("statement_id", "reviewer_id", name="uq_folklore_review"),)

    statement_id: Mapped[str] = mapped_column(String(64), index=True)
    reviewer_id: Mapped[str] = mapped_column(String(64), index=True)
    vote: Mapped[str] = mapped_column(String(16), default="asked")  # asked | confirm | dispute | abstain
    voted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class FolkloreReport(Base, IdMixin, TimestampMixin):
    __tablename__ = "folklore_reports"
    __table_args__ = (UniqueConstraint("statement_id", "reporter_id", name="uq_folklore_report"),)

    statement_id: Mapped[str] = mapped_column(String(64), index=True)
    reporter_id: Mapped[str] = mapped_column(String(64), index=True)
    reason: Mapped[str] = mapped_column(String(200), default="")
    # set when a moderator restored the entry: kept, so the same account cannot hide it again
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
