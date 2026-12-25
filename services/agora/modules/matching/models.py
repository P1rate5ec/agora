"""Matching tables: fingerprints, co-author index, exposure counts, outcomes, learned weights, Collision of the Week."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.config import get_settings
from agora.core.db import Base, EmbeddingType, IdMixin, JSONType, TimestampMixin
from agora.core.ids import utcnow


class Fingerprint(Base, IdMixin, TimestampMixin):
    """One research fingerprint per person: an embedding plus the structured labels used for rules and "why"."""

    __tablename__ = "matching_fingerprints"

    user_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    vector: Mapped[list[float] | None] = mapped_column(EmbeddingType(get_settings().embedding_dim), nullable=True)
    # Public-only vector (fields a signed-out stranger may see) for free-text people search (audit N4).
    public_vector: Mapped[list[float] | None] = mapped_column(EmbeddingType(get_settings().embedding_dim), nullable=True)
    # `vector` plus the member's private imports: ranks who the member is shown, never how anyone else sees them.
    own_vector: Mapped[list[float] | None] = mapped_column(EmbeddingType(get_settings().embedding_dim), nullable=True)
    index_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    fields: Mapped[list] = mapped_column(JSONType, default=list)  # normalised field labels
    methods: Mapped[list] = mapped_column(JSONType, default=list)
    topics: Mapped[list] = mapped_column(JSONType, default=list)  # topic names (profile + OpenAlex)
    keywords: Mapped[list] = mapped_column(JSONType, default=list)
    coauthors: Mapped[list] = mapped_column(JSONType, default=list)  # coauthor keys from integrations
    needs: Mapped[list] = mapped_column(JSONType, default=list)  # tokens from open questions (for complementary skills)
    goals: Mapped[list] = mapped_column(JSONType, default=list)
    languages: Mapped[list] = mapped_column(JSONType, default=list)
    career_stage: Mapped[str] = mapped_column(String(64), default="")
    n_works: Mapped[int] = mapped_column(Integer, default=0)
    # When there was first enough to match on (parts.substantial). Set once and never moved, so editing a profile does
    # not make someone "new" again (newfit.py).
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)


class CoauthorKey(Base, IdMixin):
    """One row per (member, co-author key): `Fingerprint.coauthors` as an indexed table, so "who shares a co-author
    with me" is an index lookup instead of a scan of every fingerprint (coauthor_index.py). Derived data: written
    with the fingerprint, deleted with it."""

    __tablename__ = "matching_coauthor_keys"
    __table_args__ = (UniqueConstraint("user_id", "key", name="uq_matching_coauthor_keys_pair"),)

    user_id: Mapped[str] = mapped_column(String(64), index=True)
    key: Mapped[str] = mapped_column(String(200), index=True)  # as stored in Fingerprint.coauthors
    norm: Mapped[str] = mapped_column(String(200), index=True)  # fingerprint._key(key): bare id, lower case


class Exposure(Base, IdMixin):
    """How many members' suggestion lists a person appeared in during one ISO week (exposure.py). A bare count:
    never who saw them."""

    __tablename__ = "matching_exposure"
    __table_args__ = (UniqueConstraint("user_id", "week", name="uq_matching_exposure_user_week"),)

    user_id: Mapped[str] = mapped_column(String(64), index=True)  # the person shown
    week: Mapped[str] = mapped_column(String(16), index=True)  # ISO week, e.g. 2026-W49
    shown: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class ExposureCounted(Base, IdMixin):
    """The last ISO week in which a member's list was counted, so reloading the page never counts twice. It says
    that the member opened suggestions that week, not whom they saw."""

    __tablename__ = "matching_exposure_counted"

    user_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)  # the viewer
    week: Mapped[str] = mapped_column(String(16), default="")


class Answers(Base, IdMixin, TimestampMixin):
    """A member's answers to the matching questions (answers.py). `levels`: offers/wants/importance/distance ->
    shown | matching | off. `importance`: wish in lower case -> low | high (normal is not stored). `distance`: 1 (my own
    field) to 5 (as far as possible); None or 3: no preference."""

    __tablename__ = "matching_answers"

    user_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    offers: Mapped[list] = mapped_column(JSONType, default=list)
    wants: Mapped[list] = mapped_column(JSONType, default=list)
    levels: Mapped[dict] = mapped_column(JSONType, default=dict)
    importance: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    distance: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Recognition(Base, IdMixin, TimestampMixin):
    """May this member's co-authors recognise them? (recognition.py) A row exists only once the member has chosen."""

    __tablename__ = "matching_recognition"

    user_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    recognised: Mapped[bool] = mapped_column(Boolean, default=True)


class OverlapChoice(Base, IdMixin, TimestampMixin):
    """May match cards name what this member and the reader both list? (overlap.py) A row exists only once the member
    has chosen."""

    __tablename__ = "matching_overlap"

    user_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    shown: Mapped[bool] = mapped_column(Boolean, default=True)


class NewFit(Base, IdMixin, TimestampMixin):
    """A member's choice about the notice "new people fit your work" (newfit.py). A row exists only once they chose.
    Times only: never who was found."""

    __tablename__ = "matching_new_fit"

    user_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    wanted: Mapped[bool] = mapped_column(Boolean, default=False)
    # People ready after this moment are new to the member: moved by a notice and by opening their suggestions.
    since: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    looked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)  # last weekly look
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Outcome(Base, IdMixin):
    """Every observed outcome of a suggestion. `features` is the ranking feature snapshot used by the learner."""

    __tablename__ = "matching_outcomes"

    user_id: Mapped[str] = mapped_column(String(64), index=True)  # the person acting / rating
    other_id: Mapped[str] = mapped_column(String(64), index=True)
    # save | skip | unsave | request_sent | request_accepted | fit_good | fit_bad
    kind: Mapped[str] = mapped_column(String(32), index=True)
    features: Mapped[dict] = mapped_column(JSONType, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class Saved(Base, IdMixin):
    """Current saved state (outcomes are the append-only history)."""

    __tablename__ = "matching_saved"
    __table_args__ = (UniqueConstraint("user_id", "other_id", name="uq_matching_saved_pair"),)

    user_id: Mapped[str] = mapped_column(String(64), index=True)
    other_id: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Weights(Base, IdMixin, TimestampMixin):
    """Ranking weights tuned by the learner. One row, key "global"."""

    __tablename__ = "matching_weights"

    key: Mapped[str] = mapped_column(String(32), unique=True, default="global")
    weights: Mapped[dict] = mapped_column(JSONType, default=dict)
    n_outcomes: Mapped[int] = mapped_column(Integer, default=0)


class CollisionOptIn(Base, IdMixin, TimestampMixin):
    __tablename__ = "matching_collision_optins"

    user_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    opted_in: Mapped[bool] = mapped_column(Boolean, default=True)


class Collision(Base, IdMixin):
    """A weekly cross-field intro. `pair_key` (sorted ids) is unique so a pair never repeats."""

    __tablename__ = "matching_collisions"

    pair_key: Mapped[str] = mapped_column(String(140), unique=True, index=True)
    user_a: Mapped[str] = mapped_column(String(64), index=True)
    user_b: Mapped[str] = mapped_column(String(64), index=True)
    week: Mapped[str] = mapped_column(String(16), index=True)  # ISO week, e.g. 2026-W49
    bridge: Mapped[str] = mapped_column(String(500), default="")
    score: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DevSeedState(Base, IdMixin, TimestampMixin):
    """TEST-ONLY (matching/devseed.py): what an account looked like before the synthetic community was seeded, kept in
    the database so `--remove` works from any container. `created_at` is when this account was first seeded."""

    __tablename__ = "matching_devseed_state"

    user_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    snapshot: Mapped[dict] = mapped_column(JSONType, default=dict)
    syncs: Mapped[dict] = mapped_column(JSONType, default=dict)  # {"YYYY-MM-DD": syncs the seed counted that day}
