"""Co-op tables. Every change to a co-op runs under the lock on its `coopmodel_coops` row (access.lock_coop)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin


class CMCoop(Base, IdMixin, TimestampMixin):
    __tablename__ = "coopmodel_coops"
    name: Mapped[str] = mapped_column(String(200))
    purpose: Mapped[str] = mapped_column(String(2000), default="")
    base_model: Mapped[str] = mapped_column(String(200), default="")
    council_group_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)  # reps vote here via governance
    created_by: Mapped[str] = mapped_column(String(64), index=True)
    rulebook: Mapped[dict] = mapped_column(JSONType)
    rulebook_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    # Where rounds usually run: {kind: workspace | neutral_ground | ftlab, ref}. A round's vote may name another place.
    training_location: Mapped[dict] = mapped_column(JSONType, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="active")  # active | closed
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CMMember(Base, IdMixin, TimestampMixin):
    __tablename__ = "coopmodel_members"
    __table_args__ = (UniqueConstraint("coop_id", "group_id"),)
    coop_id: Mapped[str] = mapped_column(String(64), index=True)
    group_id: Mapped[str] = mapped_column(String(64), index=True)
    rep_user_id: Mapped[str] = mapped_column(String(64), index=True)  # "" = the seat is empty
    # pending | active | declined | withdrawn | left
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    agreed_version: Mapped[int | None] = mapped_column(Integer, nullable=True)  # rulebook version the group agreed to
    leaving_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # notice given
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CMInvite(Base, IdMixin, TimestampMixin):
    """A representative shows the co-op to someone, who may then apply with a group they run."""

    __tablename__ = "coopmodel_invites"
    __table_args__ = (UniqueConstraint("coop_id", "user_id"),)
    coop_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    invited_by: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | used | declined | withdrawn
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CMContribution(Base, IdMixin, TimestampMixin):
    """A dataset descriptor with a hash. The data itself never passes through Agora."""

    __tablename__ = "coopmodel_contributions"
    # One live entry per file and co-op: the same file listed twice would count twice in the shares.
    __table_args__ = (Index("uq_coopmodel_live_file", "coop_id", "sha256", unique=True,
                            postgresql_where=text("status IN ('pending', 'active')"),
                            sqlite_where=text("status IN ('pending', 'active')")),)
    coop_id: Mapped[str] = mapped_column(String(64), index=True)
    group_id: Mapped[str] = mapped_column(String(64), index=True)
    submitted_by: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(200))
    descriptor: Mapped[dict] = mapped_column(JSONType, default=dict)
    sha256: Mapped[str] = mapped_column(String(64))
    seal_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    weight: Mapped[int] = mapped_column(Integer, default=1)  # contribution units, e.g. records
    status: Mapped[str] = mapped_column(String(16), default="active")  # pending | active | rejected | withdrawn
    checked_by_group: Mapped[str | None] = mapped_column(String(64), nullable=True)
    note: Mapped[str] = mapped_column(String(500), default="", server_default="")  # why it was not accepted


class CMDecision(Base, IdMixin, TimestampMixin):
    """What a vote in the council is about, frozen when the vote opens: who votes for which group, each group's
    units, the exact terms and the data a round would use. Nothing added later can change a running vote."""

    __tablename__ = "coopmodel_decisions"
    coop_id: Mapped[str] = mapped_column(String(64), index=True)
    proposal_id: Mapped[str] = mapped_column(String(64), unique=True)
    action: Mapped[str] = mapped_column(String(32))
    subject_id: Mapped[str] = mapped_column(String(64), default="")
    title: Mapped[str] = mapped_column(String(300), default="")
    payload: Mapped[dict] = mapped_column(JSONType, default=dict)
    proposer_id: Mapped[str] = mapped_column(String(64), index=True)
    group_id: Mapped[str] = mapped_column(String(64))
    voters: Mapped[dict] = mapped_column(JSONType, default=dict)  # user_id -> group_id
    units: Mapped[dict] = mapped_column(JSONType, default=dict)  # group_id -> units
    contribution_ids: Mapped[list] = mapped_column(JSONType, default=list)
    closes_at: Mapped[str] = mapped_column(String(40), default="")
    # open | applied | not_applied (passed, but could not be carried out) | rejected | withdrawn
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)
    outcome: Mapped[str] = mapped_column(String(500), default="")
    result: Mapped[dict] = mapped_column(JSONType, default=dict)


class CMRound(Base, IdMixin, TimestampMixin):
    __tablename__ = "coopmodel_rounds"
    __table_args__ = (UniqueConstraint("coop_id", "number", name="uq_coopmodel_round_number"),)
    coop_id: Mapped[str] = mapped_column(String(64), index=True)
    number: Mapped[int] = mapped_column(Integer)
    proposal_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    opened_by_group: Mapped[str] = mapped_column(String(64), default="", server_default="")
    location: Mapped[dict] = mapped_column(JSONType, default=dict)  # {kind, ref, host_group_id, simulated, how}
    contribution_ids: Mapped[list] = mapped_column(JSONType, default=list)
    weights: Mapped[dict] = mapped_column(JSONType, default=dict)  # group_id -> units in this round
    changes: Mapped[list] = mapped_column(JSONType, default=list)  # data taken out after the vote
    job_ref: Mapped[str | None] = mapped_column(String(200), nullable=True)  # e.g. the Neutral Ground session
    # planned (approved; no result yet) | reported (another group must check it) | done | cancelled
    status: Mapped[str] = mapped_column(String(16), default="planned")
    reported_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reported_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reported_group_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    note: Mapped[str] = mapped_column(String(2000), default="", server_default="")


class CMModelVersion(Base, IdMixin, TimestampMixin):
    __tablename__ = "coopmodel_versions"
    __table_args__ = (UniqueConstraint("coop_id", "version"),)
    coop_id: Mapped[str] = mapped_column(String(64), index=True)
    version: Mapped[int] = mapped_column(Integer)
    round_id: Mapped[str] = mapped_column(String(64))
    sha256: Mapped[str] = mapped_column(String(64))
    shares: Mapped[dict] = mapped_column(JSONType)  # group_id -> basis points, sums to 10000
    register_history: Mapped[list] = mapped_column(JSONType, default=list)
    evidence: Mapped[dict] = mapped_column(JSONType, default=dict)  # {kind, ...}: how the file was checked
    terms: Mapped[dict] = mapped_column(JSONType, default=dict)  # licence and reserve, frozen at release
    # trained | released | withdrawn (nobody left who may release it)
    status: Mapped[str] = mapped_column(String(16), default="trained")
    licence: Mapped[str] = mapped_column(String(64), default="")
    ip_record_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class CMLicense(Base, IdMixin, TimestampMixin):
    __tablename__ = "coopmodel_licenses"
    coop_id: Mapped[str] = mapped_column(String(64), index=True)
    version_id: Mapped[str] = mapped_column(String(64), index=True)
    licensee: Mapped[str] = mapped_column(String(300))
    terms: Mapped[str] = mapped_column(Text, default="")
    proposal_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ended: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))


class CMStatement(Base, IdMixin, TimestampMixin):
    """A revenue distribution statement. A computation only: no money moves here."""

    __tablename__ = "coopmodel_statements"
    coop_id: Mapped[str] = mapped_column(String(64), index=True)
    version_id: Mapped[str] = mapped_column(String(64), index=True)
    period: Mapped[str] = mapped_column(String(64), default="")
    amount_minor: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(8), default="USD")
    reserve_minor: Mapped[int] = mapped_column(Integer, default=0)
    lines: Mapped[list] = mapped_column(JSONType, default=list)
    proposal_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class CMPurge(Base, IdMixin, TimestampMixin):
    """A group left under a rulebook with `purge_request`: each remaining group says it deleted its copies."""

    __tablename__ = "coopmodel_purges"
    coop_id: Mapped[str] = mapped_column(String(64), index=True)
    group_id: Mapped[str] = mapped_column(String(64), index=True)  # the group whose data must go
    items: Mapped[list] = mapped_column(JSONType, default=list)  # [{name, sha256}]
    waiting: Mapped[list] = mapped_column(JSONType, default=list)  # group ids that have not answered yet
    confirmed: Mapped[dict] = mapped_column(JSONType, default=dict)  # group_id -> ISO time
