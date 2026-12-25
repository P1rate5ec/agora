"""Neutral Ground tables. The control plane stores names, hashes, seals, signatures and audit entries,
never the groups' material itself (that lives on the provisioned ground: in memory with the fake provider,
in a host directory and per-run containers with the container provider)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, String, Text, false, true
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin


class GroundSession(Base, IdMixin, TimestampMixin):
    __tablename__ = "neutralground_sessions"

    group_a_id: Mapped[str] = mapped_column(String(64), index=True)
    group_b_id: Mapped[str] = mapped_column(String(64), index=True)  # "" while an invited person has not chosen one
    invited_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    # An admin of EACH group must approve a program before it runs. Fixed when the session is proposed.
    run_approval: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    # Opened by another module (Score) through api.open_session; that module's own two-sided agreement covers its runs.
    managed: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    expiry_warned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    opened_by: Mapped[str] = mapped_column(String(64))
    purpose: Mapped[str] = mapped_column(Text, default="")
    meta: Mapped[dict] = mapped_column(JSONType, default=dict)
    # proposed -> open -> (wiping ->) wiped ; proposed -> cancelled ; proposed -> failed (no room could be made; the
    # invited group can try again). "wiping": closed for everyone, the ground is not confirmed destroyed yet.
    status: Mapped[str] = mapped_column(String(16), default="proposed", index=True)
    accepted_a_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    accepted_b_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ttl_days: Mapped[int] = mapped_column(default=30)
    provider: Mapped[str] = mapped_column(String(32), default="fake")
    provider_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    attested: Mapped[bool] = mapped_column(default=False)
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    wiped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    wipe_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    wipe_seal_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class ManifestItem(Base, IdMixin, TimestampMixin):
    __tablename__ = "neutralground_manifest_items"

    session_id: Mapped[str] = mapped_column(String(64), index=True)
    group_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(256))
    sha256: Mapped[str] = mapped_column(String(64))
    seal_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    size: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    staged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # its bytes are in the room
    name_shared: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())  # other side sees the name


class ExportRequest(Base, IdMixin, TimestampMixin):
    __tablename__ = "neutralground_exports"

    session_id: Mapped[str] = mapped_column(String(64), index=True)
    requested_by: Mapped[str] = mapped_column(String(64))
    artifact_name: Mapped[str] = mapped_column(String(256))
    sha256: Mapped[str] = mapped_column(String(64))
    summary: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending | released | declined | voided
    signatures: Mapped[dict] = mapped_column(JSONType, default=dict)  # {group_id: {"user_id", "at"}}
    seal_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    run_id: Mapped[str | None] = mapped_column(String(64), nullable=True)  # set for a file a program wrote


class AuditEntry(Base, IdMixin, TimestampMixin):
    __tablename__ = "neutralground_audit"

    session_id: Mapped[str] = mapped_column(String(64), index=True)
    actor_id: Mapped[str] = mapped_column(String(64), index=True)
    group_id: Mapped[str | None] = mapped_column(String(64), nullable=True)  # the side the actor acted for
    action: Mapped[str] = mapped_column(String(48))
    data: Mapped[dict] = mapped_column(JSONType, default=dict)


class GroundRun(Base, IdMixin, TimestampMixin):
    """One sealed job on the ground. Outputs are listed by name/hash/size with the export request that
    holds each one for 2-of-2 approval; their bytes stay on the ground. Job logs are not kept."""

    __tablename__ = "neutralground_runs"

    session_id: Mapped[str] = mapped_column(String(64), index=True)
    requested_by: Mapped[str] = mapped_column(String(64))
    command: Mapped[list] = mapped_column(JSONType, default=list)
    summary: Mapped[str] = mapped_column(Text, default="")
    program: Mapped[str | None] = mapped_column(Text, nullable=True)  # Python source both groups read before approving
    timeout_s: Mapped[int | None] = mapped_column(nullable=True)
    output_files: Mapped[list | None] = mapped_column(JSONType, nullable=True)  # the only names /out may contain
    approvals: Mapped[dict | None] = mapped_column(JSONType, nullable=True)  # {group_id: {"user_id", "at"}}
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # proposed -> queued -> running -> succeeded | failed | timeout | oom | output_rejected | error
    # proposed -> declined | withdrawn | outdated (the files in the room changed) | voided (the room closed)
    status: Mapped[str] = mapped_column(String(16), default="running")
    exit_code: Mapped[int | None] = mapped_column(nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(nullable=True)
    info: Mapped[dict] = mapped_column(JSONType, default=dict)  # image, limits, container name
    outputs: Mapped[list] = mapped_column(JSONType, default=list)  # [{name, sha256, size, export_id}]
