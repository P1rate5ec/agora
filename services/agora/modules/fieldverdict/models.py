"""Field Verdict tables. Question and answer text is encrypted at rest (secrets_store.py) and never published."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, Integer, LargeBinary, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin


class FVModel(IdMixin, TimestampMixin, Base):
    __tablename__ = "fieldverdict_models"
    label: Mapped[str] = mapped_column(String(120))
    vendor: Mapped[str] = mapped_column(String(120))
    vendor_domains: Mapped[list] = mapped_column(JSONType, default=list)
    provider: Mapped[str] = mapped_column(String(200), default="fake")  # builtin:<tier> | llm[:<tier>] | endpoint | fake[:x]
    zero_retention: Mapped[bool] = mapped_column(Boolean, default=False)  # provider terms: no training, no retention
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # provider "endpoint": the vendor's own API, called through houseexam.api.endpoint_runner
    api_style: Mapped[str] = mapped_column(String(16), default="")
    base_url: Mapped[str] = mapped_column(String(300), default="")
    model_name: Mapped[str] = mapped_column(String(120), default="")
    secret: Mapped[str] = mapped_column(Text, default="")  # sealed with core.crypto.seal_secret; never returned


class Question(IdMixin, TimestampMixin, Base):
    __tablename__ = "fieldverdict_questions"
    owner_id: Mapped[str] = mapped_column(String(64), index=True)
    field: Mapped[str] = mapped_column(String(80), index=True)
    nonce: Mapped[bytes] = mapped_column(LargeBinary)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    status: Mapped[str] = mapped_column(String(16), default="active")  # active | paused (judges objected) | retired
    retire_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    is_gold: Mapped[bool] = mapped_column(Boolean, default=False)


class Answer(IdMixin, TimestampMixin, Base):
    __tablename__ = "fieldverdict_answers"
    question_id: Mapped[str] = mapped_column(String(64), index=True)
    model_id: Mapped[str] = mapped_column(String(64), index=True)  # "__decoy__" for a gold question's wrong answer
    nonce: Mapped[bytes] = mapped_column(LargeBinary)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)


class Matchup(IdMixin, TimestampMixin, Base):
    """status: open | voted | skipped | void (the question ended, or the judge declared a conflict)."""
    __tablename__ = "fieldverdict_matchups"
    voter_id: Mapped[str] = mapped_column(String(64), index=True)
    field: Mapped[str] = mapped_column(String(80), index=True)
    question_id: Mapped[str] = mapped_column(String(64), index=True)
    left_answer_id: Mapped[str] = mapped_column(String(64))
    right_answer_id: Mapped[str] = mapped_column(String(64))
    left_model_id: Mapped[str] = mapped_column(String(64))
    right_model_id: Mapped[str] = mapped_column(String(64))
    choice: Mapped[str | None] = mapped_column(String(8), nullable=True)  # A | B | tie
    is_gold: Mapped[bool] = mapped_column(Boolean, default=False)
    gold_passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="open")
    counted: Mapped[bool] = mapped_column(Boolean, default=True)  # False: the judge's own question, or a conflict
    pair_key: Mapped[str | None] = mapped_column(String(80), nullable=True)  # one vote per person per pair, ever
    skip_reason: Mapped[str] = mapped_column(String(24), default="")
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("uq_fieldverdict_matchups_open", "voter_id", "field", unique=True,
              postgresql_where=text("status = 'open'"), sqlite_where=text("status = 'open'")),
        Index("uq_fieldverdict_matchups_pair", "voter_id", "pair_key", unique=True),
    )


class ConflictDeclaration(IdMixin, TimestampMixin, Base):
    __tablename__ = "fieldverdict_conflicts"
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    vendor: Mapped[str] = mapped_column(String(120))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # withdrawn: still binds until


class Board(IdMixin, TimestampMixin, Base):
    """The published ranking of one field, recomputed at most once a day (so no single vote can be read off it)."""
    __tablename__ = "fieldverdict_boards"
    field: Mapped[str] = mapped_column(String(80), unique=True)
    data: Mapped[dict] = mapped_column(JSONType, default=dict)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Collection(IdMixin, TimestampMixin, Base):
    """Staff asked for answers in one field; the worker collects them. status: queued | done | failed."""
    __tablename__ = "fieldverdict_collections"
    field: Mapped[str] = mapped_column(String(80), index=True)
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    requested_by: Mapped[str] = mapped_column(String(64))
    made: Mapped[int] = mapped_column(Integer, default=0)
    failures: Mapped[dict] = mapped_column(JSONType, default=dict)  # model id -> failures in this collection
    note: Mapped[str] = mapped_column(String(300), default="")
