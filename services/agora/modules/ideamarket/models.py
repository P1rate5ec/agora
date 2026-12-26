"""Idea Market tables. The full idea text is stored encrypted at rest (agora.core.crypto) and only ever returned
to its owner or to a builder whose Idea Agreement both humans signed."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin


class Idea(IdMixin, TimestampMixin, Base):
    __tablename__ = "ideamarket_ideas"

    owner_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(200))
    teaser: Mapped[str] = mapped_column(Text)
    full_text_enc: Mapped[str] = mapped_column(Text)  # Fernet token, never logged, never in events
    fields: Mapped[list] = mapped_column(JSONType, default=list)
    terms: Mapped[dict] = mapped_column(JSONType, default=dict)
    # The sealed value: HMAC over the text's SHA-256 with `salt_enc` (the secret code, encrypted at rest). Rows from before
    # the code (salt_enc NULL) hold the plain SHA-256, which nobody but the owner is shown: a guess could be tested on it.
    sha256: Mapped[str] = mapped_column(String(64))
    salt_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    seal_id: Mapped[str] = mapped_column(String(96))
    status: Mapped[str] = mapped_column(String(16), default="private", index=True)  # private | sealed | matched | withdrawn
    prior_art: Mapped[dict | None] = mapped_column(JSONType, nullable=True)  # {novelty, similar, checked_at}
    # goes up when the title, teaser or fields change; scores and the prior-art hint belong to one version
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")


class IdeaScore(IdMixin, TimestampMixin, Base):
    __tablename__ = "ideamarket_scores"
    __table_args__ = (UniqueConstraint("idea_id", "expert_id", name="uq_ideamarket_score"),)

    idea_id: Mapped[str] = mapped_column(String(64), index=True)
    expert_id: Mapped[str] = mapped_column(String(64), index=True)
    novelty: Mapped[int] = mapped_column(Integer)
    specificity: Mapped[int] = mapped_column(Integer)
    feasibility: Mapped[int] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(Text, default="")
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")  # the idea version that was scored


class IdeaMatch(IdMixin, TimestampMixin, Base):
    __tablename__ = "ideamarket_matches"

    idea_id: Mapped[str] = mapped_column(String(64), index=True)
    owner_id: Mapped[str] = mapped_column(String(64), index=True)
    builder_id: Mapped[str] = mapped_column(String(64), index=True)
    pitch: Mapped[str] = mapped_column(Text, default="")
    # (invited ->) proposed -> accepted -> signed ; an unsigned match can end as declined (by the originator),
    # withdrawn (by the builder) or expired
    status: Mapped[str] = mapped_column(String(16), default="proposed", index=True)
    terms: Mapped[dict] = mapped_column(JSONType, default=dict)  # this match's own terms; both sides can propose changes
    terms_by: Mapped[str | None] = mapped_column(String(64), nullable=True)  # who changed them last
    agreement: Mapped[str | None] = mapped_column(Text, nullable=True)  # the exact text both sign, kept as signed
    agreement_sha256: Mapped[str] = mapped_column(String(64), default="")  # hash of that text
    overlap_check: Mapped[str] = mapped_column(String(16), default="skipped")  # done | skipped | failed
    overlap: Mapped[dict | None] = mapped_column(JSONType, nullable=True)  # referee answers only, no secrets
    owner_signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    builder_signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    idea_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")  # the wording it was about
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    deal_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class IdeaReveal(IdMixin, TimestampMixin, Base):
    """Audit log: every time a builder (not the owner) is shown the full idea text."""

    __tablename__ = "ideamarket_reveals"

    idea_id: Mapped[str] = mapped_column(String(64), index=True)
    match_id: Mapped[str] = mapped_column(String(64), index=True)
    viewer_id: Mapped[str] = mapped_column(String(64), index=True)
