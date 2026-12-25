from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Date, DateTime, Index, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin


def _one_per_group(status: str) -> Index:
    where = text(f"status = '{status}'")
    return Index(f"uq_rulebooks_one_{status}", "group_id", unique=True, postgresql_where=where, sqlite_where=where)


class Rulebook(Base, IdMixin, TimestampMixin):
    """A group's agreement on who owns what. Status: proposed | active | superseded | rejected (vote failed or had no
    quorum) | withdrawn | outdated (a newer version was already in force) | not_applied (passed, could not apply)."""

    __tablename__ = "rulebooks_rulebooks"
    __table_args__ = (UniqueConstraint("group_id", "version", name="uq_rulebooks_group_version"),
                      _one_per_group("active"), _one_per_group("proposed"))

    group_id: Mapped[str] = mapped_column(String(64), index=True)
    template: Mapped[str] = mapped_column(String(32))
    params: Mapped[dict] = mapped_column(JSONType, default=dict)
    version: Mapped[int] = mapped_column(default=1)
    status: Mapped[str] = mapped_column(String(16), default="proposed", index=True)
    proposal_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    proposed_by: Mapped[str] = mapped_column(String(64))


class Objection(Base, IdMixin, TimestampMixin):
    """A member objects to default owners computed for a new title, within the window. One row per member and title;
    withdrawing sets `withdrawn_at`, objecting again (inside the window) clears it."""

    __tablename__ = "rulebooks_objections"
    __table_args__ = (UniqueConstraint("title_id", "user_id", name="uq_rulebooks_objection"),)

    group_id: Mapped[str] = mapped_column(String(64), index=True)
    title_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MemberExit(Base, IdMixin):
    __tablename__ = "rulebooks_exits"

    group_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    rule: Mapped[str] = mapped_column(String(32))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RuledTitle(Base, IdMixin, TimestampMixin):
    """Which titles got their owners from a rulebook (learnt from `ipregistry.title_created`; ids only)."""

    __tablename__ = "rulebooks_titles"
    __table_args__ = (UniqueConstraint("title_id", name="uq_rulebooks_title"),)

    title_id: Mapped[str] = mapped_column(String(64))
    group_id: Mapped[str] = mapped_column(String(64), index=True)
    rulebook_id: Mapped[str] = mapped_column(String(64))


class Acknowledgement(Base, IdMixin, TimestampMixin):
    """A group admin's note that a research office (or similar) acknowledged a rulebook. Recorded, never verified."""

    __tablename__ = "rulebooks_acknowledgements"

    group_id: Mapped[str] = mapped_column(String(64), index=True)
    rulebook_id: Mapped[str] = mapped_column(String(64), index=True)
    office: Mapped[str] = mapped_column(String(200))
    statement: Mapped[str] = mapped_column(Text)
    acknowledged_on: Mapped[date] = mapped_column(Date)
    added_by: Mapped[str] = mapped_column(String(64))
