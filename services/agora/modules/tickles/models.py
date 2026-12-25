"""Tables for Tickles: tickles, proposals, votes, canon entries, reality-meter ratings."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, TimestampMixin


class Tickle(Base, IdMixin, TimestampMixin):
    __tablename__ = "tickles_tickles"
    group_id: Mapped[str] = mapped_column(String(64), index=True)
    created_by: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(200))
    premise: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[str] = mapped_column(String(16), default="hypothetical")  # hypothetical | worldbuilding | scifi_real
    visibility: Mapped[str] = mapped_column(String(8), default="private", index=True)  # public | private
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)  # open | archived


class TickleProposal(Base, IdMixin, TimestampMixin):
    __tablename__ = "tickles_proposals"
    tickle_id: Mapped[str] = mapped_column(String(64), index=True)
    proposer_id: Mapped[str] = mapped_column(String(64), index=True)
    by_agent: Mapped[bool] = mapped_column(Boolean, default=False)
    text: Mapped[str] = mapped_column(Text)
    parent_canon_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # open | accepted | rejected | withdrawn | removed
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)
    close_reason: Mapped[str] = mapped_column(String(24), default="")  # threshold | outvoted | expired | superseded
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    canon_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    branch_id: Mapped[str | None] = mapped_column(String(64), nullable=True)  # continues this branch (None = main)
    branch_name: Mapped[str] = mapped_column(String(80), default="", server_default="")  # name of a new fork
    replaces_canon_id: Mapped[str | None] = mapped_column(String(64), nullable=True)  # rewrites that entry
    base_revision: Mapped[int | None] = mapped_column(Integer, nullable=True)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # the count as it stood when voting closed (membership changes later do not rewrite history)
    final_yes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    final_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    final_threshold: Mapped[int | None] = mapped_column(Integer, nullable=True)
    final_members: Mapped[int | None] = mapped_column(Integer, nullable=True)


class TickleVote(Base, IdMixin, TimestampMixin):
    __tablename__ = "tickles_votes"
    __table_args__ = (UniqueConstraint("proposal_id", "user_id"),)
    proposal_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    vote: Mapped[str] = mapped_column(String(4))  # yes | no


class TickleCanon(Base, IdMixin, TimestampMixin):
    """One accepted entry of a tickle's canon page. `position` orders the page (1, 2, 3, ...)."""

    __tablename__ = "tickles_canon"
    __table_args__ = (UniqueConstraint("tickle_id", "position"),)
    tickle_id: Mapped[str] = mapped_column(String(64), index=True)
    position: Mapped[int] = mapped_column(Integer)
    proposal_id: Mapped[str] = mapped_column(String(64), index=True)
    author_id: Mapped[str] = mapped_column(String(64), index=True)
    by_agent: Mapped[bool] = mapped_column(Boolean, default=False)
    text: Mapped[str] = mapped_column(Text)
    # Light branching: set when this entry forks an alternative continuation after another canon entry.
    parent_canon_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    branch_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    removed: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    revision: Mapped[int] = mapped_column(Integer, default=1, server_default="1")


class TickleBranch(Base, IdMixin, TimestampMixin):
    """An alternate canon: the main line up to `from_canon_id`, then its own entries. Born only from a group vote."""

    __tablename__ = "tickles_branches"
    __table_args__ = (UniqueConstraint("tickle_id", "name"),)
    tickle_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(80))
    from_canon_id: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[str] = mapped_column(String(64))


class TickleRevision(Base, IdMixin, TimestampMixin):
    __tablename__ = "tickles_revisions"
    __table_args__ = (UniqueConstraint("canon_id", "revision"),)
    canon_id: Mapped[str] = mapped_column(String(64), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    author_id: Mapped[str] = mapped_column(String(64), index=True)
    by_agent: Mapped[bool] = mapped_column(Boolean, default=False)
    text: Mapped[str] = mapped_column(Text)


class TickleEvidence(Base, IdMixin, TimestampMixin):
    """A cited link for the reality meter, added and weighed by humans only."""

    __tablename__ = "tickles_evidence"
    __table_args__ = (UniqueConstraint("tickle_id", "url"),)
    tickle_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    url: Mapped[str] = mapped_column(String(500))
    title: Mapped[str] = mapped_column(String(200))
    note: Mapped[str] = mapped_column(String(1000), default="")
    direction: Mapped[str] = mapped_column(String(8))  # toward | against


class TickleEvidenceVote(Base, IdMixin, TimestampMixin):
    __tablename__ = "tickles_evidence_votes"
    __table_args__ = (UniqueConstraint("evidence_id", "user_id"),)
    evidence_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    verdict: Mapped[str] = mapped_column(String(8))  # holds | weak


class TickleReality(Base, IdMixin, TimestampMixin):
    __tablename__ = "tickles_reality"
    __table_args__ = (UniqueConstraint("tickle_id", "user_id"),)
    tickle_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    score: Mapped[int] = mapped_column(Integer)


class TickleReport(Base, IdMixin, TimestampMixin):
    """Something members reported, for the staff queue. Who reported is kept by moderation only."""

    __tablename__ = "tickles_reports"
    __table_args__ = (UniqueConstraint("target", "target_id"),)
    tickle_id: Mapped[str] = mapped_column(String(64), index=True)
    target: Mapped[str] = mapped_column(String(16))  # tickle | proposal | canon | evidence
    target_id: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str] = mapped_column(String(32), default="")  # the latest one
    reports: Mapped[int] = mapped_column(Integer, default=0)
