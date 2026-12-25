from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin


class HHRecord(Base, IdMixin, TimestampMixin):
    """A Human Hand Record for one work. status: draft | sealed. A sealed record never changes; a correction is a
    new record (`previous_id`, `version` + 1). `canonical` is the exact text that was hashed and signed."""

    __tablename__ = "humanhand_records"

    item_id: Mapped[str] = mapped_column(String(64), index=True)  # linked registry title or own reference; may be ""
    title: Mapped[str] = mapped_column(String(300))
    group_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    created_by: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(16), default="draft")
    seal_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    record_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    sealed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    previous_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    canonical: Mapped[str | None] = mapped_column(Text, nullable=True)
    openings: Mapped[dict | None] = mapped_column(JSONType, nullable=True)  # names/notes behind the commitments
    signature: Mapped[str | None] = mapped_column(String(128), nullable=True)
    public_key: Mapped[str | None] = mapped_column(String(64), nullable=True)


class HHEntry(Base, IdMixin, TimestampMixin):
    """One human contribution. `evidence` holds references only (ids, fingerprints, a short label), never content."""

    __tablename__ = "humanhand_entries"

    record_id: Mapped[str] = mapped_column(String(64), index=True)
    category: Mapped[str] = mapped_column(String(32))
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    happened_at: Mapped[str] = mapped_column(String(32))  # ISO date or datetime
    summary: Mapped[str] = mapped_column(Text, default="")
    evidence: Mapped[list] = mapped_column(JSONType, default=list)
    added_by: Mapped[str] = mapped_column(String(64))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    disputed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dispute_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class HHAIUse(Base, IdMixin, TimestampMixin):
    """AI involvement: which agent/model did what. source: declared | agents_audit."""

    __tablename__ = "humanhand_ai_uses"

    record_id: Mapped[str] = mapped_column(String(64), index=True)
    agent_or_model: Mapped[str] = mapped_column(String(200))
    tasks: Mapped[list] = mapped_column(JSONType, default=list)
    source: Mapped[str] = mapped_column(String(16), default="declared")
    detail: Mapped[dict] = mapped_column(JSONType, default=dict)  # counts / first/last timestamps only
    added_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
