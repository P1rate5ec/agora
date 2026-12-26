"""Tables: notifications_items, notifications_preferences, notifications_devices, notifications_outbox,
notifications_email_outbox, notifications_email_notices, notifications_mail_suppressions."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, Integer, String, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin
from agora.core.ids import utcnow


class NotificationItem(Base, IdMixin):
    __tablename__ = "notifications_items"
    __table_args__ = (
        # One item per (member, external reference): concurrent creators of the same reference collide here
        # (NULL refs never collide). The second index backs the stable (created_at, id) keyset cursor.
        UniqueConstraint("user_id", "ref", name="uq_notifications_items_user_ref"),
        Index("ix_notifications_items_user_created_id", "user_id", "created_at", "id"),
    )

    user_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[dict] = mapped_column(JSONType, default=dict)
    source: Mapped[str] = mapped_column(String(16), default="agora")  # agora | chat | feed
    ref: Mapped[str | None] = mapped_column(String(128), index=True)  # external id, used to de-duplicate
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class NotificationPreference(Base, IdMixin, TimestampMixin):
    __tablename__ = "notifications_preferences"

    user_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    # {"<kind or kind prefix>": {"in_app": bool, "push": bool, "email_digest": bool, "email": bool}}; "*" is the default.
    # A missing "email" means the member never chose: notices.email_default() decides (AGORA_NOTIFY_EMAIL_DEFAULT).
    kinds: Mapped[dict] = mapped_column(JSONType, default=dict)
    quiet_start: Mapped[str | None] = mapped_column(String(5), nullable=True)  # "22:00" local time
    quiet_end: Mapped[str | None] = mapped_column(String(5), nullable=True)  # "07:00"
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    push_include_body: Mapped[bool] = mapped_column(Boolean, default=False)
    # Pause all (push, e-mail digest) until this time; PAUSED_FOREVER = until turned back on. security.* is never paused.
    paused_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    email_include_body: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    email_opt_out: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())  # one-click unsubscribe
    digest_every: Mapped[str] = mapped_column(String(8), default="daily", server_default="daily")  # daily | weekly
    digest_last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notice_last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # notices.py throttle
    list_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # last opened the list
    language: Mapped[str | None] = mapped_column(String(2), nullable=True)  # en | fr, for e-mail; None = never said


class PushDevice(Base, IdMixin, TimestampMixin):
    __tablename__ = "notifications_devices"
    __table_args__ = (UniqueConstraint("token", name="uq_notifications_devices_token"),)

    user_id: Mapped[str] = mapped_column(String(64), index=True)
    platform: Mapped[str] = mapped_column(String(8))  # ios | android | web
    token: Mapped[str] = mapped_column(String(4096))
    app_version: Mapped[str] = mapped_column(String(32), default="")
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PushOutbox(Base, IdMixin, TimestampMixin):
    __tablename__ = "notifications_outbox"

    user_id: Mapped[str] = mapped_column(String(64), index=True)
    item_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    message: Mapped[dict] = mapped_column(JSONType, default=dict)  # minimal push payload
    remaining: Mapped[list | None] = mapped_column(JSONType, nullable=True)  # device ids still to try
    # pending | sending (claimed by one sender, see claimed_until) | sent | failed | no_devices | skipped | dropped | merged
    status: Mapped[str] = mapped_column(String(12), default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    last_error: Mapped[str] = mapped_column(String(300), default="")
    claimed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)  # the sender's claim token
    claimed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # lease expiry


class EmailOutbox(Base, IdMixin, TimestampMixin):
    """Queued e-mail (security notices, digests, immediate notices). The address is looked up when sending, never stored here."""

    __tablename__ = "notifications_email_outbox"

    user_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(64))  # the notification kind, "digest" or "notice"
    subject: Mapped[str] = mapped_column(String(300))
    text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), default="pending", index=True)  # pending|sending|sent|failed|skipped|dropped
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    last_error: Mapped[str] = mapped_column(String(300), default="")
    claimed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    claimed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EmailNotice(Base, IdMixin):
    """Something a member may be e-mailed about soon (notices.py). Ids only, no name or text: the mail is written when
    it is sent, from what the member may see at that moment. Deleted once mailed, seen in the app or out of date."""

    __tablename__ = "notifications_email_notices"

    user_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(64))
    item_id: Mapped[str | None] = mapped_column(String(64), nullable=True)  # None: in-app is off for the kind
    actor_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class MailSuppression(Base, IdMixin):
    """An address Agora stopped writing to (suppression.py), kept as a keyed hash: neither the address nor the member."""

    __tablename__ = "notifications_mail_suppressions"
    __table_args__ = (UniqueConstraint("address_hash", name="uq_notifications_mail_suppressions_address_hash"),)

    address_hash: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str] = mapped_column(String(12))  # bounce | complaint
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
