"""Staff access audit tables: one row per staff access to member data, the members it touched, and break-glass
(two-person) grants for routes that expose member private content."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin
from agora.core.ids import utcnow


class StaffAccess(Base, IdMixin, TimestampMixin):
    """A staff member (admin or moderator) read or changed member data. Append-only: there is no update or delete
    route, and member deletion does not remove it (it holds ids only, no content)."""

    __tablename__ = "staffaudit_access"

    staff_user_id: Mapped[str] = mapped_column(String(64), index=True)
    role: Mapped[str] = mapped_column(String(16))  # admin | moderator | staff
    action: Mapped[str] = mapped_column(String(80), index=True)  # "<module>.<verb>", e.g. "account.ban"
    subject_user_ids: Mapped[list] = mapped_column(JSONType, default=list)
    resource_type: Mapped[str] = mapped_column(String(64), default="")
    resource_id: Mapped[str] = mapped_column(String(128), default="")
    reason: Mapped[str] = mapped_column(String(1000), default="")
    break_glass_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class StaffAccessSubject(Base, IdMixin):
    """Index row: member `subject_user_id` was touched by access `access_id` (so a member can list their entries)."""

    __tablename__ = "staffaudit_subjects"

    access_id: Mapped[str] = mapped_column(String(64), index=True)
    subject_user_id: Mapped[str] = mapped_column(String(64), index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class BreakGlass(Base, IdMixin, TimestampMixin):
    """A staff request to see member private content. With AGORA_STAFF_TWO_PERSON=1 a different human staff member
    must approve it; the approval is valid for a short time and only for the requester, action and resource."""

    __tablename__ = "staffaudit_breakglass"

    requester_id: Mapped[str] = mapped_column(String(64), index=True)
    requester_role: Mapped[str] = mapped_column(String(16))
    action: Mapped[str] = mapped_column(String(80))
    subject_user_ids: Mapped[list] = mapped_column(JSONType, default=list)
    resource_type: Mapped[str] = mapped_column(String(64), default="")
    resource_id: Mapped[str] = mapped_column(String(128), default="")
    reason: Mapped[str] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)  # pending|approved|denied
    approver_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used: Mapped[bool] = mapped_column(Boolean, default=False)


class AlertState(Base, IdMixin):
    """Up to when staff were told about waiting work (alerts.py): one row per kind of alert."""

    __tablename__ = "staffaudit_alert_state"

    name: Mapped[str] = mapped_column(String(16), unique=True)  # batch | urgent | reminder
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LaunchCount(Base, IdMixin, TimestampMixin):
    """One anonymous figure of the staff "Launch" page (launch.py). Holds no member id, and never an exact count of
    people: `low` is the count rounded down to a step of five, so 0 means "fewer than 5" and 20 means "20 to 24"."""

    __tablename__ = "staffaudit_launch_counts"
    __table_args__ = (UniqueConstraint("scope", "bucket", "metric", name="uq_staffaudit_launch_counts"),)

    scope: Mapped[str] = mapped_column(String(8))  # total | day | cohort | run (the last day that was counted)
    bucket: Mapped[str] = mapped_column(String(10), default="")  # YYYY-MM-DD; cohort: the Monday of the invite week
    metric: Mapped[str] = mapped_column(String(24))
    low: Mapped[int] = mapped_column(Integer, default=0)  # metric median_hours: hours, not people
