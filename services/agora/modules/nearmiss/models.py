from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin


class NMCircle(Base, IdMixin, TimestampMixin):
    """A named circle of groups a team can share near-misses with. Who is in it: NMCircleGroup."""

    __tablename__ = "nearmiss_circles"
    name: Mapped[str] = mapped_column(String(120))
    owner_group_id: Mapped[str] = mapped_column(String(64), index=True)
    created_by: Mapped[str] = mapped_column(String(64))
    group_ids: Mapped[list] = mapped_column(JSONType, default=list)  # legacy; moved to NMCircleGroup by the migration
    join_code: Mapped[str] = mapped_column(String(32), default="", server_default="", index=True)


class NMCircleGroup(Base, IdMixin, TimestampMixin):
    """One group's place in a circle, or the memory of one (so a "no" is respected for a while). Only that group's own
    admin can make it `accepted`."""

    __tablename__ = "nearmiss_circle_groups"
    __table_args__ = (UniqueConstraint("circle_id", "group_id", name="uq_nearmiss_circle_groups_pair"),)
    circle_id: Mapped[str] = mapped_column(String(64), index=True)
    group_id: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(16), default="invited")
    # invited | accepted | declined (said no, or left) | removed (by the circle's admins); the last two hold no place
    invited_by: Mapped[str] = mapped_column(String(64), default="")
    answered_by: Mapped[str] = mapped_column(String(64), default="")


class NMSettings(Base, IdMixin, TimestampMixin):
    __tablename__ = "nearmiss_settings"
    group_id: Mapped[str] = mapped_column(String(64), unique=True)
    members_may_share: Mapped[bool] = mapped_column(Boolean, default=False)  # default: admins only


class NMReport(Base, IdMixin, TimestampMixin):
    """A filed near-miss. Only the scrubbed text is stored; the raw text is never persisted. Other teams only ever see
    `test`, and only once it has been released into its pool (release.py)."""

    __tablename__ = "nearmiss_reports"
    group_id: Mapped[str] = mapped_column(String(64), index=True)
    filed_by: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(300))
    asked: Mapped[str] = mapped_column(String(4000))
    did_wrong: Mapped[str] = mapped_column(String(4000))
    why_mattered: Mapped[str] = mapped_column(String(4000), default="")
    severity: Mapped[str] = mapped_column(String(16))  # low | medium | high | critical
    environment: Mapped[str] = mapped_column(String(300), default="")
    checklist: Mapped[dict] = mapped_column(JSONType, default=dict)
    redactions: Mapped[dict] = mapped_column(JSONType, default=dict)
    test: Mapped[dict] = mapped_column(JSONType)  # common schema: {schema, prompt, property, severity, environment}
    audience: Mapped[dict] = mapped_column(JSONType)  # {kind: group|circle|all_verified, group_id|circle_id}
    pool_key: Mapped[str] = mapped_column(String(160), index=True)
    status: Mapped[str] = mapped_column(String(16), default="shared", index=True)  # shared | withdrawn | removed
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class NMResult(Base, IdMixin, TimestampMixin):
    """One team's pass/fail on one test. Only the outcome is kept, never the agent's output."""

    __tablename__ = "nearmiss_results"
    __table_args__ = (UniqueConstraint("report_id", "group_id"),)
    report_id: Mapped[str] = mapped_column(String(64), index=True)
    group_id: Mapped[str] = mapped_column(String(64), index=True)
    reported_by: Mapped[str] = mapped_column(String(64), index=True)
    passed: Mapped[bool] = mapped_column(Boolean)
