"""Tables for group invitations and join requests. Groups and members themselves are core tables."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, TimestampMixin
from agora.core.ids import utcnow


class GroupInvite(Base, IdMixin, TimestampMixin):
    __tablename__ = "groups_invites"

    group_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)  # the invitee
    invited_by: Mapped[str] = mapped_column(String(64))
    # pending | accepted | declined | revoked
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class GroupJoinRequest(Base, IdMixin, TimestampMixin):
    __tablename__ = "groups_join_requests"

    group_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    note: Mapped[str] = mapped_column(String(500), default="")
    # pending | approved | declined
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    decided_by: Mapped[str | None] = mapped_column(String(64), nullable=True)


class GroupMemberOrigin(Base, IdMixin):
    """How a membership began (third-pass audit N2). One row per join; the latest row for (group, user) describes the
    current membership. `chosen` is True only when the member took the step themselves: created the group, accepted an
    invite, or had their own join request approved. The rule for younger members counts only chosen memberships."""
    __tablename__ = "groups_member_origins"

    group_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    # created | invite | join_request | direct | system
    via: Mapped[str] = mapped_column(String(24))
    by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)  # inviter, approving admin or adder
    chosen: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class GroupRemoval(Base, IdMixin):
    """A member removed by a group admin (third-pass audit N14). While `lifted_at` is empty, only a group admin can
    bring them back (an admin's invite or an admin approving their join request lifts it)."""
    __tablename__ = "groups_removals"

    group_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    removed_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    lifted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lifted_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
