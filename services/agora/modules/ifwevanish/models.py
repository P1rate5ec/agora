"""If We Vanish tables. Agora stores hashes, seal ids, wrapped key pieces and (small deposits only) ciphertext; never
the readable material, and never a raw key."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin


class IwvDeposit(IdMixin, TimestampMixin, Base):
    __tablename__ = "ifwevanish_deposits"
    __table_args__ = (UniqueConstraint("company_id", "client_ref", name="uq_ifwevanish_deposit_client_ref"),)

    company_id: Mapped[str] = mapped_column(String(64), index=True)  # the person who made the deposit
    group_id: Mapped[str | None] = mapped_column(String(64), index=True)  # None: a personal deposit
    client_ref: Mapped[str | None] = mapped_column(String(64))  # a repeated "create" returns the first deposit
    title: Mapped[str] = mapped_column(String(200))
    artifact_sha256: Mapped[str] = mapped_column(String(64))  # of the encrypted copy
    artifact_seal_id: Mapped[str | None] = mapped_column(String(64))
    ciphertext_location: Mapped[dict] = mapped_column(JSONType, default=dict)  # {uri, provider, size, notes}
    ciphertext: Mapped[str | None] = mapped_column(Text, deferred=True)  # small deposits: the encrypted copy (base64)
    # server: Agora holds the key under seal. threshold: the key exists only as pieces wrapped to release agents.
    mode: Mapped[str] = mapped_column(String(16), default="server")
    key_seal_id: Mapped[str | None] = mapped_column(String(64))  # server mode
    share_ref: Mapped[str] = mapped_column(String(64), default="")  # threshold mode: written inside every piece
    owner_envelope: Mapped[dict | None] = mapped_column(JSONType)  # {by, envelope}: the key wrapped to its uploader
    k: Mapped[int] = mapped_column(Integer, default=2)
    arbiter_id: Mapped[str | None] = mapped_column(String(64))  # may declare a breach
    version: Mapped[int] = mapped_column(Integer, default=1)
    heartbeat_days: Mapped[int] = mapped_column(Integer, default=30)
    challenge_days: Mapped[int] = mapped_column(Integer, default=14)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # active -> release_pending (challenge window) -> releasable (window over) -> released ; cancelled
    state: Mapped[str] = mapped_column(String(20), default="active", index=True)
    trigger: Mapped[dict] = mapped_column(JSONType, default=dict)  # {kind, by, evidence, at, answer?, closed_at?}
    challenge_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # a requested cancellation takes effect
    # The watcher's own notes (watch.py): nothing moves towards a release unless a warning really went out first.
    warned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notices: Mapped[list] = mapped_column(JSONType, default=list)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    hold_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    health: Mapped[str] = mapped_column(String(16), default="ok")
    history: Mapped[list] = mapped_column(JSONType, default=list)


class IwvAgent(IdMixin, TimestampMixin, Base):
    """A named release agent. The row goes when they step down or their account is deleted (history keeps the fact)."""

    __tablename__ = "ifwevanish_agents"
    __table_args__ = (UniqueConstraint("deposit_id", "user_id", name="uq_ifwevanish_agent"),)

    deposit_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    accepted: Mapped[bool] = mapped_column(Boolean, default=False)
    envelope: Mapped[dict | None] = mapped_column(JSONType)  # threshold mode: their key piece, wrapped to their key
    key_fingerprint: Mapped[str] = mapped_column(String(64), default="")  # the vault key it was wrapped to
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IwvHandover(IdMixin, TimestampMixin, Base):
    """Threshold mode: one agent's key piece, wrapped again to one recipient's key at release."""

    __tablename__ = "ifwevanish_handovers"
    __table_args__ = (UniqueConstraint("deposit_id", "agent_id", "recipient_id", name="uq_ifwevanish_handover"),)

    deposit_id: Mapped[str] = mapped_column(String(64), index=True)
    agent_id: Mapped[str] = mapped_column(String(64), index=True)
    recipient_id: Mapped[str] = mapped_column(String(64), index=True)
    envelope: Mapped[dict] = mapped_column(JSONType)
    key_fingerprint: Mapped[str] = mapped_column(String(64), default="")


class IwvVersion(IdMixin, TimestampMixin, Base):
    __tablename__ = "ifwevanish_versions"
    __table_args__ = (UniqueConstraint("deposit_id", "version", name="uq_ifwevanish_version"),)

    deposit_id: Mapped[str] = mapped_column(String(64), index=True)
    version: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    seal_id: Mapped[str | None] = mapped_column(String(64))
    note: Mapped[str] = mapped_column(Text, default="")


class IwvBeneficiary(IdMixin, TimestampMixin, Base):
    __tablename__ = "ifwevanish_beneficiaries"
    __table_args__ = (UniqueConstraint("deposit_id", "user_id", name="uq_ifwevanish_beneficiary"),)

    deposit_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    licence_ref: Mapped[str] = mapped_column(String(200), default="")
    active_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
