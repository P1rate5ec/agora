"""Two-Way References tables. Nothing here is ever returned raw to a counterparty: see the views in conversations.py."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, Text, false
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin


class Lab(Base, IdMixin, TimestampMixin):
    __tablename__ = "labrefs_labs"

    name: Mapped[str] = mapped_column(String(200))
    institution: Mapped[str] = mapped_column(String(200), default="", server_default="")
    institution_domain: Mapped[str] = mapped_column(String(200), default="", index=True)
    pi_orcid: Mapped[str] = mapped_column(String(32), index=True)  # never returned by any route
    created_by: Mapped[str] = mapped_column(String(64), index=True)
    hidden: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())  # by staff
    # "Can people ask about this lab?" as last published. Recomputed weekly, so it never moves the moment one person
    # joins or leaves (pool.py); who is really asked is decided live.
    pool_open: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    pool_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Affiliation(Base, IdMixin, TimestampMixin):
    """A verified lab membership. Stores the evidence TYPE only, never documents."""

    __tablename__ = "labrefs_affiliations"

    lab_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(16), default="former")  # former | current
    evidence: Mapped[str] = mapped_column(String(32))  # coauthorship | orcid_employment
    open_to_questions: Mapped[bool] = mapped_column(Boolean, default=True)  # current members must opt in
    # When the evidence last held. None: it does not (any more, or it was checked under older rules): never asked.
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Inquiry(Base, IdMixin, TimestampMixin):
    __tablename__ = "labrefs_inquiries"

    lab_id: Mapped[str] = mapped_column(String(64), index=True)
    candidate_id: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(16), default="open")  # open | closed
    alias: Mapped[str] = mapped_column(String(60), default="", server_default="")  # one-off name shown to those asked
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Invite(Base, IdMixin, TimestampMixin):
    """A private 'are you willing?' ask in one alum's inbox. The candidate never sees invites."""

    __tablename__ = "labrefs_invites"

    inquiry_id: Mapped[str] = mapped_column(String(64), index=True)
    member_id: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | accepted | declined
    thread_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class Thread(Base, IdMixin, TimestampMixin):
    """One private Q&A between a candidate and one alum. Participant ids are random per thread. The candidate sees it
    only once `released`; until then not even its existence."""

    __tablename__ = "labrefs_threads"

    inquiry_id: Mapped[str] = mapped_column(String(64), index=True)
    candidate_id: Mapped[str] = mapped_column(String(64), index=True)
    member_id: Mapped[str] = mapped_column(String(64), index=True)
    candidate_pid: Mapped[str] = mapped_column(String(40))
    member_pid: Mapped[str] = mapped_column(String(40))
    candidate_persona: Mapped[dict] = mapped_column(JSONType, default=dict)  # {pen_name, at_institution, orcid}
    member_persona: Mapped[dict] = mapped_column(JSONType, default=dict)  # {pen_name}: one-off, never the profile's
    answers: Mapped[dict] = mapped_column(JSONType, default=dict)  # structured answers from the alum
    status: Mapped[str] = mapped_column(String(16), default="open")  # open | closed
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    release_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    released: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    answers_release_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    answers_released: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    reported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The member left: over for them at once, but the asker sees it only from `closing_at` on (conversations.member_left).
    closing_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closing_take_back: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())


class Message(Base, IdMixin):
    __tablename__ = "labrefs_messages"

    thread_id: Mapped[str] = mapped_column(String(64), index=True)
    author_pid: Mapped[str] = mapped_column(String(40))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    release_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    released: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())


class Barred(Base, IdMixin, TimestampMixin):
    """An account staff stopped from using this feature after a report (staff never see which account it is)."""

    __tablename__ = "labrefs_barred"

    user_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
