"""Tables for Race Radar. No draft text is stored: keyword sets are kept only as keyed (HMAC) tags, and the group's
own label, the alerted paper and the reason for an alert are sealed (see keyed.py)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, EmbeddingType, IdMixin, JSONType, TimestampMixin


class RadarFingerprint(Base, IdMixin, TimestampMixin):
    __tablename__ = "raceradar_fingerprints"

    group_id: Mapped[str] = mapped_column(String(64), index=True)
    created_by: Mapped[str] = mapped_column(String(64))
    label: Mapped[str] = mapped_column(Text, default="")  # sealed; the group's own private name for the draft
    vector: Mapped[list | None] = mapped_column(EmbeddingType(), nullable=True)  # legacy (scheme 1); no longer filled
    keyword_hashes: Mapped[list] = mapped_column(JSONType, default=list)  # word tags
    phrase_hashes: Mapped[list | None] = mapped_column(JSONType, nullable=True)  # word-pair tags
    scheme: Mapped[int] = mapped_column(Integer, default=1, server_default="1")  # 1 = unkeyed (legacy), 2 = keyed
    key_name: Mapped[str] = mapped_column(String(32), default="tags", server_default="tags")  # the RadarKey of the tags
    categories: Mapped[list] = mapped_column(JSONType, default=list)  # public arXiv categories to watch
    blind: Mapped[bool] = mapped_column(Boolean, default=False)  # opted in to double-blind overlap (v2)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class RadarAlert(Base, IdMixin, TimestampMixin):
    """A private alert for one group: a public preprint close to one of its drafts. No score is stored or shown."""

    __tablename__ = "raceradar_alerts"
    __table_args__ = (UniqueConstraint("group_id", "paper_key", name="uq_raceradar_alerts_group_paper"),)

    group_id: Mapped[str] = mapped_column(String(64), index=True)
    fingerprint_id: Mapped[str] = mapped_column(String(64), index=True)
    paper_key: Mapped[str] = mapped_column(String(300), index=True)  # keyed tag of the paper's id
    paper: Mapped[dict] = mapped_column(JSONType, default=dict)  # sealed public metadata
    why: Mapped[str] = mapped_column(Text, default="", server_default="")  # sealed: public words shared with the draft
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dismissed_by: Mapped[str] = mapped_column(String(64), default="", server_default="")


class RadarOverlap(Base, IdMixin, TimestampMixin):
    """Double-blind overlap between two groups' fingerprints. Identities revealed only if both consent in time."""

    __tablename__ = "raceradar_overlaps"
    __table_args__ = (UniqueConstraint("fingerprint_a", "fingerprint_b", name="uq_raceradar_overlaps_pair"),)

    fingerprint_a: Mapped[str] = mapped_column(String(64), index=True)
    fingerprint_b: Mapped[str] = mapped_column(String(64), index=True)
    group_a: Mapped[str] = mapped_column(String(64), index=True)
    group_b: Mapped[str] = mapped_column(String(64), index=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    window_ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consent_a: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    consent_b: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    consent_a_by: Mapped[str] = mapped_column(String(64), default="", server_default="")
    consent_b_by: Mapped[str] = mapped_column(String(64), default="", server_default="")
    # pending | revealed | declined | expired | closed (what each side sees: overlaps.view_status)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    seal_ids: Mapped[list] = mapped_column(JSONType, default=list)


class RadarRun(Base, IdMixin):
    __tablename__ = "raceradar_runs"

    kind: Mapped[str] = mapped_column(String(16))  # preprint | overlap
    ran_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    checked: Mapped[int] = mapped_column(Integer, default=0)


class RadarCursor(Base, IdMixin):
    """Where the preprint watch got to, per arXiv category. `failed` = the last fetch did not work (retried hourly)."""

    __tablename__ = "raceradar_cursors"

    category: Mapped[str] = mapped_column(String(40), unique=True)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failed: Mapped[bool] = mapped_column(Boolean, default=False)
    # the last fetch hit the page limit: older papers of that stretch were never looked at (staff numbers show it)
    cut_short: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())


class RadarKey(Base, IdMixin, TimestampMixin):
    """The server's tagging key, sealed with AGORA_SECRETS_KEY (which is not in the database)."""

    __tablename__ = "raceradar_keys"

    name: Mapped[str] = mapped_column(String(32), unique=True)
    sealed: Mapped[str] = mapped_column(Text)
