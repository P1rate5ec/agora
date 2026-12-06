from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, TimestampMixin


class AccountProvisioning(Base, IdMixin, TimestampMixin):
    """One row per user: did the Zulip and Mastodon accounts get created, and why not if not."""

    __tablename__ = "account_provisioning"

    user_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    zulip_status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | ok | failed | skipped
    mastodon_status: Mapped[str] = mapped_column(String(16), default="pending")  # also not_linked (feed link not done)
    zulip_error: Mapped[str] = mapped_column(Text, default="")  # short message only, never secrets
    mastodon_error: Mapped[str] = mapped_column(Text, default="")
    deprovision_error: Mapped[str] = mapped_column(Text, default="")  # last failure of a ban/delete/unban call
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AccountFeedLink(Base, IdMixin, TimestampMixin):
    """A pending feed-engine link: the OAuth `state` sent to the engine, bound to one user, single use (deleted when used), short-lived."""

    __tablename__ = "account_feed_links"

    state: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    code_verifier: Mapped[str] = mapped_column(Text)  # PKCE verifier, sealed (agora.core.crypto); never returned
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
