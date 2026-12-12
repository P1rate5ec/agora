"""Reputation tables. The credit ledger is append-only: an undo adds a negative reversal row."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, Integer, String, UniqueConstraint, true
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, TimestampMixin
from agora.core.ids import utcnow


class ReputationCredit(Base, IdMixin):
    """One Radiant grant (amount > 0) or the reversal of one (amount < 0, `reverses_id` set)."""

    __tablename__ = "reputation_credits"
    __table_args__ = (Index("ix_reputation_credits_user_source", "user_id", "source_key"),)

    user_id: Mapped[str] = mapped_column(String(64), index=True)
    amount: Mapped[int] = mapped_column(Integer)
    # what earned it: an event type ("assists.accepted"), "award.<kind>" or "manual"
    source_event: Mapped[str] = mapped_column(String(100))
    source_id: Mapped[str] = mapped_column(String(200), default="")
    # idempotency key: source_event + source_id (+ earner); one live credit per (user_id, source_key)
    source_key: Mapped[str] = mapped_column(String(320))
    from_user_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    group_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # amount before caps (so a moderator can see what the caps dropped)
    requested: Mapped[int] = mapped_column(Integer, default=0)
    reverses_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    reason: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class ReputationAward(Base, IdMixin):
    __tablename__ = "reputation_awards"

    kind: Mapped[str] = mapped_column(String(32), index=True)  # prime_radiant | vault | seldon_crisis | whisper_ship | peer
    giver_id: Mapped[str] = mapped_column(String(64), index=True)
    receiver_id: Mapped[str] = mapped_column(String(64), index=True)
    group_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    target_kind: Mapped[str | None] = mapped_column(String(32), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    note: Mapped[str] = mapped_column(String(500), default="")
    visible: Mapped[bool] = mapped_column(Boolean, default=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    # Review M2: False when the receiver muted or restricted the giver (or their contact preferences filter them).
    # The giver sees a normal award; the receiver never sees it, is never told and gets no Radiants. Never in award_view.
    delivered: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())


class ReputationSettings(Base, IdMixin, TimestampMixin):
    __tablename__ = "reputation_settings"

    user_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    rank_visibility: Mapped[str] = mapped_column(String(16), default="private")  # public | connections | private
    under_review: Mapped[bool] = mapped_column(Boolean, default=False)
    bombadil_nod: Mapped[bool] = mapped_column(Boolean, default=False)
    # highest step already announced, so a reversal and re-earn never repeats a rank-up notification
    highest_step: Mapped[int] = mapped_column(Integer, default=1)


class ReputationGroupSettings(Base, IdMixin, TimestampMixin):
    """Spec 2.7: owners can turn recognition off in sensitive groups (default on)."""

    __tablename__ = "reputation_group_settings"

    group_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    recognition_enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class ReputationItem(Base, IdMixin, TimestampMixin):
    """One votable thing (a forum question, a forum answer or reply, a Home post or reply), Reddit-style.

    `kind` is "post" (counts toward post Radiants) or "comment" (comment Radiants). `net` is the sum of the
    counted votes; the author's Radiants from it follow the curve in rules.json (karma section)."""

    __tablename__ = "reputation_items"
    __table_args__ = (UniqueConstraint("source", "item_id", name="uq_reputation_items_source_item"),)

    source: Mapped[str] = mapped_column(String(32))  # questions | home
    item_id: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(16))  # post | comment
    author_id: Mapped[str] = mapped_column(String(64), index=True)
    group_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    anonymous: Mapped[bool] = mapped_column(Boolean, default=False)
    removed: Mapped[bool] = mapped_column(Boolean, default=False)  # removed by a moderator: stops counting
    net: Mapped[int] = mapped_column(Integer, default=0)


class ReputationVote(Base, IdMixin, TimestampMixin):
    """One member's current vote on one item. `counted` is decided when the vote is cast (pair cap, voter age,
    blocks) and kept while the vote stays non-zero, so a vote ring cannot farm Radiants by flipping votes."""

    __tablename__ = "reputation_votes"
    __table_args__ = (UniqueConstraint("item_ref", "voter_id", name="uq_reputation_votes_item_voter"),
                      Index("ix_reputation_votes_pair", "voter_id", "author_id"))

    item_ref: Mapped[str] = mapped_column(String(64), index=True)  # ReputationItem.id
    voter_id: Mapped[str] = mapped_column(String(64), index=True)
    author_id: Mapped[str] = mapped_column(String(64), index=True)
    value: Mapped[int] = mapped_column(Integer, default=0)  # -1 | 0 | 1
    counted: Mapped[bool] = mapped_column(Boolean, default=False)
    # when the current non-zero vote was first cast (the pair-cap window counts from here)
    cast_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
