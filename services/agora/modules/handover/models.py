"""Tables for "Unfinished Business": exit interviews, handover documents and privately listed stalled projects."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Index, String, Text, UniqueConstraint, false, text
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin

_UNFINISHED = text("status IN ('open', 'review')")


class HandoverInterview(Base, IdMixin, TimestampMixin):
    """One person's handover for one group. Only that person sees the answers and the draft; the group sees only the
    text they filed (`filed_text`)."""

    __tablename__ = "handover_interviews"
    __table_args__ = (Index("uq_handover_interviews_unfinished", "group_id", "leaver_id", unique=True,
                            postgresql_where=_UNFINISHED, sqlite_where=_UNFINISHED),)

    group_id: Mapped[str] = mapped_column(String(64), index=True)
    leaver_id: Mapped[str] = mapped_column(String(64), index=True)  # "" after account deletion (filed text stays)
    # open | review | approved (filed) | declined
    status: Mapped[str] = mapped_column(String(16), default="open")
    # [{"q": str, "a": str | None, "kind": "base" | "followup", "skipped": bool}]  a=None: not answered yet
    turns: Mapped[list] = mapped_column(JSONType, default=list)
    saved_answer: Mapped[str | None] = mapped_column(Text, nullable=True)  # half-typed answer to the open question
    use_ai: Mapped[bool] = mapped_column(default=False, server_default=false())  # consent for THIS handover
    draft: Mapped[str | None] = mapped_column(Text, nullable=True)
    draft_by_ai: Mapped[bool] = mapped_column(default=False)
    version: Mapped[int] = mapped_column(default=0, server_default=text("0"))  # number of the current draft
    filed_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    filed_by_ai: Mapped[bool] = mapped_column(default=False, server_default=false())
    filed_version: Mapped[int | None] = mapped_column(nullable=True)
    filed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class HandoverVersion(Base, IdMixin, TimestampMixin):
    __tablename__ = "handover_versions"
    __table_args__ = (UniqueConstraint("interview_id", "version", name="uq_handover_versions_number"),)

    interview_id: Mapped[str] = mapped_column(String(64), index=True)
    version: Mapped[int] = mapped_column()
    source: Mapped[str] = mapped_column(String(16))  # ai | answers | edit
    by_ai: Mapped[bool] = mapped_column(default=False)
    text: Mapped[str] = mapped_column(Text)


class HandoverProject(Base, IdMixin, TimestampMixin):
    """A stalled project a group lists to find someone who can finish it."""

    __tablename__ = "handover_projects"

    group_id: Mapped[str] = mapped_column(String(64), index=True)
    created_by: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(300))
    summary: Mapped[str] = mapped_column(Text, default="")
    skills: Mapped[list] = mapped_column(JSONType, default=list)
    credit_offered: Mapped[str] = mapped_column(String(1000), default="")
    status: Mapped[str] = mapped_column(String(16), default="open")  # open | agreed | closed
    on_board: Mapped[bool] = mapped_column(default=False, server_default=false())  # anonymous teaser on the board
    rights_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class HandoverMatch(Base, IdMixin, TimestampMixin):
    __tablename__ = "handover_matches"
    __table_args__ = (UniqueConstraint("project_id", "user_id", name="uq_handover_matches_person"),)

    project_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    # offered | interested | terms_proposed | agreed | declined | closed | ended
    status: Mapped[str] = mapped_column(String(16), default="offered")
    terms: Mapped[str | None] = mapped_column(Text, nullable=True)
    terms_version: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    proposed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ledger_entry_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class HandoverAgreement(Base, IdMixin, TimestampMixin):
    """The record of accepted credit terms (also copied to the contribution ledger when that is switched on)."""

    __tablename__ = "handover_agreements"

    project_id: Mapped[str] = mapped_column(String(64), index=True)
    match_id: Mapped[str] = mapped_column(String(64), index=True)
    finisher_id: Mapped[str] = mapped_column(String(64), index=True)
    proposed_by: Mapped[str] = mapped_column(String(64))
    terms: Mapped[str] = mapped_column(Text)
    ledger_entry_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
