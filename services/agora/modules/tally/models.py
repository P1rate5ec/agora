"""Tables for "Has Anyone Tried This?".

Answers are stored WITHOUT a group id, a user id or a time, so that even a database reader cannot link an answer to
a group. Deliveries (the inbox rows) know the group, but they are only shown to that group's members and are removed
after the question ends.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, EmbeddingType, IdMixin, JSONType, TimestampMixin


class TallyGroupSettings(Base, IdMixin, TimestampMixin):
    __tablename__ = "tally_group_settings"

    group_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    opted_out: Mapped[bool] = mapped_column(Boolean, default=False)
    topics: Mapped[list] = mapped_column(JSONType, default=list)
    # Match questions on `topics` alone, never on the group's name and description.
    topics_only: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class TallyGroupIndex(Base, IdMixin, TimestampMixin):
    """Cached vector of the text a group is matched on, so asking never embeds groups (refreshed by the job)."""

    __tablename__ = "tally_group_index"

    group_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    model: Mapped[str] = mapped_column(String(128))  # which embedding model made the vector
    text_hash: Mapped[str] = mapped_column(String(64))
    source_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # groups.updated_at it was built from
    vector: Mapped[list | None] = mapped_column(EmbeddingType(), nullable=True)  # None: nothing to match on


class TallyNote(Base, IdMixin, TimestampMixin):
    """A group's private notes (entered by members). Never shown outside the group."""

    __tablename__ = "tally_notes"

    group_id: Mapped[str] = mapped_column(String(64), index=True)
    created_by: Mapped[str] = mapped_column(String(64), index=True)
    text: Mapped[str] = mapped_column(Text)
    # The writer agreed that the group's AI may read this note when it drafts.
    ai_ok: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    vector: Mapped[list | None] = mapped_column(EmbeddingType(), nullable=True)


class TallyQuestion(Base, IdMixin, TimestampMixin):
    __tablename__ = "tally_questions"

    asker_id: Mapped[str] = mapped_column(String(64), index=True)
    text: Mapped[str] = mapped_column(Text)
    tags: Mapped[list] = mapped_column(JSONType, default=list)
    k: Mapped[int] = mapped_column(Integer, default=3)
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)  # open | closed
    routed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # The next daily moment at which new answers may be added to `shown`. None: finished, nothing more will be added.
    next_look_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    # The tally as the asker sees it (a snapshot, never live), how many groups it covers and the day it was made.
    shown: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    shown_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    shown_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TallyDelivery(Base, IdMixin, TimestampMixin):
    """One question in one group's inbox. Says that the group decided, never what it answered."""

    __tablename__ = "tally_deliveries"
    __table_args__ = (Index("uq_tally_deliveries_question_group", "question_id", "group_id", unique=True),)

    question_id: Mapped[str] = mapped_column(String(64), index=True)
    group_id: Mapped[str] = mapped_column(String(64), index=True)
    # pending | answered | counted | silent
    status: Mapped[str] = mapped_column(String(16), index=True, default="pending")
    ai_draft: Mapped[str | None] = mapped_column(Text, nullable=True)


class TallyResponder(Base, IdMixin):
    """One person counts once per question, however many groups they are in. `person_key` is a keyed hash of the
    question and the person; no group and no time. Deleted when the question ends."""

    __tablename__ = "tally_responders"
    __table_args__ = (Index("uq_tally_responders_question_person", "question_id", "person_key", unique=True),)

    question_id: Mapped[str] = mapped_column(String(64))
    person_key: Mapped[str] = mapped_column(String(64))


class TallyAnswer(Base, IdMixin):
    """An answer waiting for (or part of) the tally. Deliberately no group id, no user id and no timestamp."""

    __tablename__ = "tally_answers"

    question_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # answer | count
    tried: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(32), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
