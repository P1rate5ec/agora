from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin
from agora.core.ids import utcnow


class Bot(Base, IdMixin, TimestampMixin):
    __tablename__ = "bots_bots"

    owner_user_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)  # None = system
    name: Mapped[str] = mapped_column(String(100))
    handle: Mapped[str] = mapped_column(String(40), unique=True, index=True)  # used as @handle
    description: Mapped[str] = mapped_column(String(500), default="")
    kind: Mapped[str] = mapped_column(String(16), default="third_party")  # builtin | third_party
    builtin_key: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    zulip_bot_user_id: Mapped[str | None] = mapped_column(String(64))
    zulip_bot_email: Mapped[str | None] = mapped_column(String(320))
    api_key_enc: Mapped[str | None] = mapped_column(String(500))  # encrypted, never returned
    webhook_url: Mapped[str | None] = mapped_column(String(500))
    webhook_secret_enc: Mapped[str | None] = mapped_column(String(500))  # encrypted; shown once at registration
    # After a rotation the old secret keeps signing next to the new one until this time (no missed deliveries).
    webhook_secret_prev_enc: Mapped[str | None] = mapped_column(String(500), nullable=True)
    webhook_secret_prev_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    secret_rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    commands: Mapped[list] = mapped_column(JSONType, default=list)  # slash commands a third-party bot answers
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)  # active | disabled | suspended | deleted
    status_reason: Mapped[str] = mapped_column(String(40), default="", server_default="")  # owner_banned | staff | ...
    review_state: Mapped[str] = mapped_column(String(16), default="not_checked", server_default="not_checked")
    failure_streak: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # failed deliveries in a row
    is_public: Mapped[bool] = mapped_column(Boolean, default=False, index=True)  # listed in the bot directory
    rate_limit_per_min: Mapped[int] = mapped_column(Integer, default=20)


class BotInstall(Base, IdMixin, TimestampMixin):
    __tablename__ = "bots_installs"
    __table_args__ = (UniqueConstraint("group_id", "bot_id", name="uq_bots_install"),)

    group_id: Mapped[str] = mapped_column(String(64), index=True)
    bot_id: Mapped[str] = mapped_column(String(64), index=True)
    installed_by: Mapped[str] = mapped_column(String(64))
    config: Mapped[dict] = mapped_column(JSONType, default=dict)
    state: Mapped[dict] = mapped_column(JSONType, default=dict)  # built-in bots keep their own bookkeeping here
    last_tick_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BotCall(Base, IdMixin):
    """One delivery to a third-party bot; used for rate limiting. Holds no message text."""

    __tablename__ = "bots_calls"

    bot_id: Mapped[str] = mapped_column(String(64), index=True)
    group_id: Mapped[str] = mapped_column(String(64))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class SkillEntry(Base, IdMixin, TimestampMixin):
    __tablename__ = "bots_skills"

    group_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(8))  # offer | want
    skill: Mapped[str] = mapped_column(String(100))


class SkillSwap(Base, IdMixin, TimestampMixin):
    __tablename__ = "bots_swaps"

    group_id: Mapped[str] = mapped_column(String(64), index=True)
    teacher_id: Mapped[str] = mapped_column(String(64), index=True)
    learner_id: Mapped[str] = mapped_column(String(64), index=True)
    skill: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(16), default="proposed")  # proposed | scheduled | done
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reminded: Mapped[bool] = mapped_column(Boolean, default=False)


class BotDm(Base, IdMixin, TimestampMixin):
    """A direct-message conversation Agora opened between one member and one bot (the bridge bot is in it too).
    Lets inbound DMs in that conversation reach the bot, and makes opening it again return the same one."""

    __tablename__ = "bots_dms"
    __table_args__ = (UniqueConstraint("bot_id", "user_id", name="uq_bots_dm"),)

    bot_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    conversation_id: Mapped[str] = mapped_column(String(200), index=True)


class BotShare(Base, IdMixin, TimestampMixin):
    """A member agreed that an installed third-party bot gets their ordinary messages (config `receive_all`)."""

    __tablename__ = "bots_shares"
    __table_args__ = (UniqueConstraint("group_id", "bot_id", "user_id", name="uq_bots_share"),)

    group_id: Mapped[str] = mapped_column(String(64), index=True)
    bot_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)


class BotDelivery(Base, IdMixin, TimestampMixin):
    """One webhook delivery: the durable outbox row while it waits, a log line afterwards.

    `payload_enc` (the encrypted request body) and `user_id` exist only while the delivery waits; both are emptied
    the moment it is delivered, given up or cancelled, so the log never holds message content or who wrote it."""

    __tablename__ = "bots_deliveries"
    __table_args__ = (UniqueConstraint("bot_id", "source_key", name="uq_bots_delivery_source"),)

    bot_id: Mapped[str] = mapped_column(String(64), index=True)
    source_key: Mapped[str] = mapped_column(String(100))  # the chat message id: one message is delivered once
    trigger: Mapped[str] = mapped_column(String(16))  # command | mention | all_messages | direct_message | test
    group_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    dm_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    payload_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="waiting", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    problem: Mapped[str] = mapped_column(String(40), default="")
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reply: Mapped[str] = mapped_column(String(16), default="none")  # none | posted | not_posted
    noticed: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())  # "did not answer" was said
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
