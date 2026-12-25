"""Anomaly Drawer tables. Entries are private to the owner (or owning group)."""
from __future__ import annotations

import secrets
from datetime import datetime

from sqlalchemy import DateTime, String, Text, UniqueConstraint, false, text, true
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, EmbeddingType, IdMixin, JSONType, TimestampMixin


class AnomalyEntry(Base, IdMixin, TimestampMixin):
    __tablename__ = "anomaly_entries"

    creator_id: Mapped[str] = mapped_column(String(64), index=True)
    group_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    # server = the words are stored here; hash_only = only `signature` (scrambled words) and `label` are
    mode: Mapped[str] = mapped_column(String(16), default="server")
    label: Mapped[str | None] = mapped_column(String(120), nullable=True)  # the member's own name for it
    system: Mapped[str | None] = mapped_column(String(300), nullable=True)
    method: Mapped[str | None] = mapped_column(String(300), nullable=True)
    quantity: Mapped[str | None] = mapped_column(String(300), nullable=True)
    other_names: Mapped[str | None] = mapped_column(String(300), nullable=True)  # for system and quantity
    conditions: Mapped[str | None] = mapped_column(Text, nullable=True)
    expected: Mapped[str | None] = mapped_column(Text, nullable=True)
    observed: Mapped[str | None] = mapped_column(Text, nullable=True)
    magnitude: Mapped[str | None] = mapped_column(String(200), nullable=True)
    direction: Mapped[str | None] = mapped_column(String(100), nullable=True)  # one of signature.DIRECTIONS
    free_text: Mapped[str | None] = mapped_column(Text, nullable=True)  # never used for matching
    tags: Mapped[list] = mapped_column(JSONType, default=list)
    signature: Mapped[dict | None] = mapped_column(JSONType, nullable=True)  # hash_only entries
    seek_match: Mapped[bool] = mapped_column(default=True, server_default=true())  # may be compared with others' at all
    compare_meaning: Mapped[bool] = mapped_column(default=False, server_default=false())  # may be embedded (opt-in)
    vector: Mapped[list | None] = mapped_column(EmbeddingType(256), nullable=True)
    embedder: Mapped[str | None] = mapped_column(String(160), nullable=True)  # the model that made `vector`
    match_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # not compared before
    sha256: Mapped[str] = mapped_column(String(64))
    seal_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)  # active | deleted


class AnomalyMatch(Base, IdMixin, TimestampMixin):
    """Internal: `matches.view` decides what each side sees. The score is deliberately not stored."""

    __tablename__ = "anomaly_matches"
    __table_args__ = (UniqueConstraint("entry_a", "entry_b", name="uq_anomaly_match_pair"),)  # entry_a < entry_b

    entry_a: Mapped[str] = mapped_column(String(64), index=True)
    entry_b: Mapped[str] = mapped_column(String(64), index=True)
    user_a: Mapped[str] = mapped_column(String(64), index=True)
    user_b: Mapped[str] = mapped_column(String(64), index=True)
    # opaque per-match handle shown instead of any user id (SEC-005)
    handle: Mapped[str] = mapped_column(String(64), default=lambda: secrets.token_urlsafe(16), unique=True)
    same: Mapped[list] = mapped_column(JSONType, default=list, server_default=text("'[]'"))  # facets that agreed
    consent_a: Mapped[bool | None] = mapped_column(nullable=True)  # step 1: pen names
    consent_b: Mapped[bool | None] = mapped_column(nullable=True)
    names_a: Mapped[bool] = mapped_column(default=False, server_default=false())  # step 2: real names
    names_b: Mapped[bool] = mapped_column(default=False, server_default=false())
    # pending | introduced | connected | closed | void_a, void_b, void_ab: that side left before the introduction (the
    # other side is not told, and still sees it as pending)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
