"""Moderation tables: blocks, reports (the one queue), actions, appeals, audit log, rate-limit events."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin
from agora.core.ids import utcnow


class Block(Base, IdMixin, TimestampMixin):
    __tablename__ = "moderation_blocks"
    __table_args__ = (UniqueConstraint("blocker_id", "blocked_id", name="uq_moderation_block"),)

    blocker_id: Mapped[str] = mapped_column(String(64), index=True)
    blocked_id: Mapped[str] = mapped_column(String(64), index=True)


class Report(Base, IdMixin, TimestampMixin):
    __tablename__ = "moderation_reports"

    reporter_id: Mapped[str | None] = mapped_column(String(64), index=True)  # None = automatic flag
    source: Mapped[str] = mapped_column(String(16), default="user")  # user | auto
    target_kind: Mapped[str] = mapped_column(String(24), index=True)
    target_id: Mapped[str] = mapped_column(String(128), index=True)
    target_user_id: Mapped[str | None] = mapped_column(String(64), index=True)
    reason: Mapped[str] = mapped_column(String(32))
    details: Mapped[str] = mapped_column(Text, default="")
    evidence_ids: Mapped[list] = mapped_column(JSONType, default=list)
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)  # open | assigned | resolved
    assigned_to: Mapped[str | None] = mapped_column(String(64))
    resolution: Mapped[str | None] = mapped_column(String(24))
    resolution_note: Mapped[str] = mapped_column(Text, default="")
    resolved_by: Mapped[str | None] = mapped_column(String(64))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ModAction(Base, IdMixin, TimestampMixin):
    """An enforcement action against a user (warn, remove_content, suspend, ban). Appealable once."""

    __tablename__ = "moderation_actions"

    user_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(24))
    report_id: Mapped[str | None] = mapped_column(String(64), index=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    actor_id: Mapped[str] = mapped_column(String(64))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    lifted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Appeal(Base, IdMixin, TimestampMixin):
    __tablename__ = "moderation_appeals"
    __table_args__ = (UniqueConstraint("action_id", name="uq_moderation_appeal_action"),)

    action_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    text: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)  # open | upheld | overturned
    decided_by: Mapped[str | None] = mapped_column(String(64))
    decision_note: Mapped[str] = mapped_column(Text, default="")


class AuditLog(Base, IdMixin):
    __tablename__ = "moderation_audit"

    actor_id: Mapped[str] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(48), index=True)
    subject_type: Mapped[str] = mapped_column(String(24))
    subject_id: Mapped[str] = mapped_column(String(128), index=True)
    detail: Mapped[dict] = mapped_column(JSONType, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class RateEvent(Base, IdMixin):
    __tablename__ = "moderation_rate_events"

    user_id: Mapped[str] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
