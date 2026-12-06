"""Tables: notifications_items, notifications_preferences, notifications_devices, notifications_outbox."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin
from agora.core.ids import utcnow


class NotificationItem(Base, IdMixin):
    __tablename__ = "notifications_items"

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
    # {"<kind or kind prefix>": {"in_app": bool, "push": bool, "email_digest": bool}}; "*" is the default.
    kinds: Mapped[dict] = mapped_column(JSONType, default=dict)
    quiet_start: Mapped[str | None] = mapped_column(String(5), nullable=True)  # "22:00" local time
    quiet_end: Mapped[str | None] = mapped_column(String(5), nullable=True)  # "07:00"
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    push_include_body: Mapped[bool] = mapped_column(Boolean, default=False)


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
    status: Mapped[str] = mapped_column(String(12), default="pending", index=True)  # pending|sent|failed|no_devices
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    last_error: Mapped[str] = mapped_column(String(300), default="")
