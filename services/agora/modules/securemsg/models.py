"""Secure messaging tables. The server holds public keys, opaque ciphertext and the minimum routing data.

No plaintext, no subject, no group title, no sender signature (it is inside the ciphertext), no read receipts.
Queued mail is deleted when the recipient device acknowledges it, or at expiry (see mailbox.purge_expired).
"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin
from agora.core.ids import utcnow

PENDING, ACTIVE, REVOKED = "pending", "active", "revoked"
INVITED, JOINED, DECLINED = "invited", "joined", "declined"


class SecuremsgDevice(Base, IdMixin, TimestampMixin):
    __tablename__ = "securemsg_devices"

    user_id: Mapped[str] = mapped_column(String(64), index=True)
    suite: Mapped[str] = mapped_column(String(32))  # "agora-e2e/v1" | "openpgp"
    state: Mapped[str] = mapped_column(String(12), default=PENDING, server_default=REVOKED)
    fingerprint: Mapped[str] = mapped_column(String(64), default="", server_default="", index=True)
    name: Mapped[str] = mapped_column(String(40), default="", server_default="")  # shown to the owner only
    bundle: Mapped[dict | None] = mapped_column(JSONType, nullable=True)  # agora-e2e/v1 public bundle
    openpgp_key: Mapped[str | None] = mapped_column(Text, nullable=True)  # ASCII-armoured PUBLIC key only
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)  # the owner's device that vouched for it
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recovery_ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used: Mapped[date | None] = mapped_column(Date, nullable=True)  # a day, not a time
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SecuremsgKeyOwner(Base):
    """One row per key ever registered: a key belongs to one member, and a removed key never comes back."""

    __tablename__ = "securemsg_key_owners"

    fingerprint: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    retired: Mapped[bool] = mapped_column(Boolean, default=False)


class SecuremsgChallenge(Base, IdMixin):
    __tablename__ = "securemsg_challenges"

    user_id: Mapped[str] = mapped_column(String(64), index=True)
    purpose: Mapped[str] = mapped_column(String(12))  # register | approve | recover
    nonce: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class SecuremsgKeyEvent(Base, IdMixin):
    """Append-only, hash-chained history of a member's devices, which their contacts pin (history.py)."""

    __tablename__ = "securemsg_key_events"
    __table_args__ = (UniqueConstraint("user_id", "seq", name="uq_securemsg_key_events_user_seq"),)

    user_id: Mapped[str] = mapped_column(String(64), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    entry: Mapped[dict] = mapped_column(JSONType)
    hash: Mapped[str] = mapped_column(String(64))


class SecuremsgGroup(Base, TimestampMixin):
    """A small secure group. The server knows who is in it, never its title."""

    __tablename__ = "securemsg_groups"

    conv_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_user_id: Mapped[str] = mapped_column(String(64), index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)


class SecuremsgGroupMember(Base, IdMixin):
    __tablename__ = "securemsg_group_members"
    __table_args__ = (UniqueConstraint("conv_id", "user_id", name="uq_securemsg_group_members_conv_user"),)

    conv_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    state: Mapped[str] = mapped_column(String(12), default=INVITED)
    invited_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SecuremsgMessage(Base, IdMixin, TimestampMixin):
    __tablename__ = "securemsg_messages"
    __table_args__ = (UniqueConstraint("sender_user_id", "msg_id", name="uq_securemsg_messages_sender_msg"),)

    conv_id: Mapped[str] = mapped_column(String(64), index=True)  # client-chosen random id, opaque to us
    msg_id: Mapped[str] = mapped_column(String(66))  # client-chosen random id
    sender_user_id: Mapped[str] = mapped_column(String(64), index=True)
    sender_device_id: Mapped[str] = mapped_column(String(64), index=True)
    mode: Mapped[str] = mapped_column(String(32))
    header: Mapped[dict] = mapped_column(JSONType)  # {v, suite, conv, msg}: nothing else
    nonce: Mapped[str] = mapped_column(String(32), default="")
    ciphertext: Mapped[str] = mapped_column(Text)
    size: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class SecuremsgDelivery(Base, IdMixin):
    __tablename__ = "securemsg_deliveries"

    message_id: Mapped[str] = mapped_column(String(64), index=True)
    recipient_user_id: Mapped[str] = mapped_column(String(64), index=True)
    recipient_device_id: Mapped[str] = mapped_column(String(64), index=True)
    wrapped_key: Mapped[dict | None] = mapped_column(JSONType, nullable=True)  # None in openpgp mode
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
