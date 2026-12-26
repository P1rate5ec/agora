"""Outside Ear tables. Free text (situation, people to avoid, messages, thanks, reports) is encrypted (crypto.py)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text, UniqueConstraint, false, true
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin


def _when() -> Mapped[datetime | None]:
    return mapped_column(DateTime(timezone=True), nullable=True)


class Adviser(Base, IdMixin, TimestampMixin):
    __tablename__ = "outsideear_advisers"

    user_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    topics: Mapped[list] = mapped_column(JSONType, default=list)
    monthly_capacity: Mapped[int] = mapped_column(Integer, default=2)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Conversations accepted in `used_month`: capacity still counts after a conversation is erased.
    used_month: Mapped[str] = mapped_column(String(7), default="", server_default="")
    used_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class EarRequest(Base, IdMixin, TimestampMixin):
    __tablename__ = "outsideear_requests"

    requester_id: Mapped[str] = mapped_column(String(64), index=True)
    topics: Mapped[str] = mapped_column(String(500), default="")
    situation_enc: Mapped[str] = mapped_column(Text)
    named_parties_enc: Mapped[str] = mapped_column(Text)  # {"text": [...], "people": [ids]}; never returned by a route
    # matching | matched | no_match (nobody right now; retried until search_until) | closed
    status: Mapped[str] = mapped_column(String(16), default="matching", index=True)
    verified_only: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    use_pen_name: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    search_until: Mapped[datetime | None] = _when()
    closed_at: Mapped[datetime | None] = _when()


class Offer(Base, IdMixin, TimestampMixin):
    __tablename__ = "outsideear_offers"
    __table_args__ = (UniqueConstraint("request_id", "adviser_id", name="uq_outsideear_offer"),)

    request_id: Mapped[str] = mapped_column(String(64), index=True)
    adviser_id: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | accepted | passed | withdrawn | expired
    visible_at: Mapped[datetime | None] = _when()  # the adviser sees nothing before this
    expires_at: Mapped[datetime | None] = _when()
    told: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())


class Conversation(Base, IdMixin, TimestampMixin):
    __tablename__ = "outsideear_conversations"

    request_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)  # one conversation per question, ever
    requester_id: Mapped[str] = mapped_column(String(64), index=True)
    adviser_id: Mapped[str] = mapped_column(String(64), index=True)
    requester_pid: Mapped[str] = mapped_column(String(40))
    adviser_pid: Mapped[str] = mapped_column(String(40))
    requester_persona: Mapped[dict] = mapped_column(JSONType, default=dict)
    adviser_persona: Mapped[dict] = mapped_column(JSONType, default=dict)
    month: Mapped[str] = mapped_column(String(7), index=True)  # YYYY-MM, for adviser capacity
    status: Mapped[str] = mapped_column(String(16), default="open")  # open | closed
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = _when()
    end_after: Mapped[datetime | None] = _when()  # close at this moment (an account was suspended or paused)
    # Per side: when to send the next notification, when the last one went out, when they last opened the thread.
    requester_nudge_at: Mapped[datetime | None] = _when()
    requester_told_at: Mapped[datetime | None] = _when()
    requester_read_at: Mapped[datetime | None] = _when()
    adviser_nudge_at: Mapped[datetime | None] = _when()
    adviser_told_at: Mapped[datetime | None] = _when()
    adviser_read_at: Mapped[datetime | None] = _when()


class EarMessage(Base, IdMixin):
    __tablename__ = "outsideear_messages"

    conversation_id: Mapped[str] = mapped_column(String(64), index=True)
    author_pid: Mapped[str] = mapped_column(String(40))
    body_enc: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Thanks(Base, IdMixin, TimestampMixin):
    __tablename__ = "outsideear_thanks"

    conversation_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    adviser_id: Mapped[str] = mapped_column(String(64), index=True)
    text_enc: Mapped[str] = mapped_column(Text)
    via_assists: Mapped[bool] = mapped_column(Boolean, default=False)
    # Asked to count on the adviser's profile, which needs both people's consent: none | asked | done | declined
    profile_state: Mapped[str] = mapped_column(String(16), default="none", server_default="none")


class Avoid(Base, IdMixin, TimestampMixin):
    """Two people not to match again, as a keyed fingerprint of the pair (never their ids)."""

    __tablename__ = "outsideear_avoid"

    pair_tag: Mapped[str] = mapped_column(String(64), unique=True, index=True)


class EarReport(Base, IdMixin, TimestampMixin):
    """What a participant reported. Staff see the side ("asker" or "adviser"); the account is sealed until an admin
    opens it with a reason. Who reported is not stored."""

    __tablename__ = "outsideear_reports"
    __table_args__ = (UniqueConstraint("conversation_id", "reported_role", name="uq_outsideear_report"),)

    conversation_id: Mapped[str] = mapped_column(String(64), index=True)
    reported_role: Mapped[str] = mapped_column(String(16))  # requester | adviser
    reported_user_enc: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(String(32))
    note_enc: Mapped[str] = mapped_column(Text)
    evidence_enc: Mapped[str | None] = mapped_column(Text, nullable=True)  # messages the reporter chose to attach
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)  # open | resolved
    resolution: Mapped[str] = mapped_column(String(16), default="", server_default="")
    resolved_at: Mapped[datetime | None] = _when()


class Bar(Base, IdMixin, TimestampMixin):
    """Someone staff removed from Outside Ear (the rest of their account is not touched)."""

    __tablename__ = "outsideear_bars"

    user_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    report_id: Mapped[str] = mapped_column(String(64), index=True)
