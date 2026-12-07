"""Tables for group invitations and join requests. Groups and members themselves are core tables."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, TimestampMixin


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


class GroupInviteLink(Base, IdMixin, TimestampMixin):
    """A shareable invite URL (Kimi M10). The URL carries `<id>.<HMAC signature>`; the signature is never stored, so a
    copy of this table cannot forge a link. Single use (`max_uses=1`) or multi use; always expiring; revocable."""

    __tablename__ = "groups_invite_links"

    group_id: Mapped[str] = mapped_column(String(64), index=True)
    created_by: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    max_uses: Mapped[int] = mapped_column(Integer, default=1)
    uses: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_by: Mapped[str | None] = mapped_column(String(64), nullable=True)


class GroupMemberRecord(Base, IdMixin, TimestampMixin):
    """What the group remembers about one person: how they joined (provenance) and whether they left, were removed
    or are banned (third-pass N14). One row per (group, user), updated in place."""

    __tablename__ = "groups_member_records"
    __table_args__ = (UniqueConstraint("group_id", "user_id", name="uq_groups_member_records"),)

    group_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    # member | left | removed | banned
    state: Mapped[str] = mapped_column(String(16), default="member")
    # how the last membership started: created | added | invite | request | unknown
    via: Mapped[str] = mapped_column(String(16), default="unknown")
    # who let them in: the inviter (direct invite or link creator), the approving admin, or the creator who added them
    by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    link_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # who removed or banned them (admins only see this)
    acted_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
