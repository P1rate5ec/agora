from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Index, Integer, String, Text, false
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin


class Lab(IdMixin, TimestampMixin, Base):
    __tablename__ = "ftlabs_labs"
    name: Mapped[str] = mapped_column(String(160))
    field: Mapped[str] = mapped_column(String(80), index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    capacity: Mapped[int] = mapped_column(Integer, default=3)
    created_by: Mapped[str] = mapped_column(String(64))


class LabStaff(IdMixin, TimestampMixin, Base):
    __tablename__ = "ftlabs_staff"
    __table_args__ = (Index("uq_ftlabs_staff_lab_user", "lab_id", "user_id", unique=True),)
    lab_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(120), default="expert")


class Engagement(IdMixin, TimestampMixin, Base):
    __tablename__ = "ftlabs_engagements"
    lab_id: Mapped[str] = mapped_column(String(64), index=True)
    group_id: Mapped[str] = mapped_column(String(64), index=True)
    requested_by: Mapped[str] = mapped_column(String(64))
    goal: Mapped[str] = mapped_column(Text)
    base_model: Mapped[str] = mapped_column(String(200))
    training_location: Mapped[str] = mapped_column(String(32), default="group_workspace")
    staff_ids: Mapped[list] = mapped_column(JSONType, default=list)
    lead_id: Mapped[str | None] = mapped_column(String(64), nullable=True)  # who proposed the plan (deal seller)
    # ---- the plan (terms): changing any of it makes a new version that the group must agree to again
    terms_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    plan_note: Mapped[str] = mapped_column(Text, default="", server_default="")
    plan_spec: Mapped[dict] = mapped_column(JSONType, default=dict, server_default="{}")  # proposed training settings
    milestones: Mapped[list] = mapped_column(JSONType, default=list)  # [{title, due, done}]
    acceptance_mode: Mapped[str] = mapped_column(String(16), default="exam", server_default="exam")  # exam | manual
    acceptance_exam_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    acceptance_exam_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    acceptance_exam_items: Mapped[list] = mapped_column(JSONType, default=list, server_default="[]")  # item ids
    acceptance_threshold: Mapped[float] = mapped_column(Float, default=0.0)
    price_minor: Mapped[int] = mapped_column(Integer, default=0)
    currency: Mapped[str] = mapped_column(String(8), default="USD")
    deal_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    agreed_terms_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    agreed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # requested -> scoped -> agreed -> training -> trained -> accepted -> handed_over ; or declined | cancelled | failed
    status: Mapped[str] = mapped_column(String(16), default="requested")
    end_reason: Mapped[str] = mapped_column(Text, default="", server_default="")
    # ---- acceptance: always one exact model (job + weights hash)
    accepted_job_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    accepted_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    accepted_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acceptance_note: Mapped[str] = mapped_column(Text, default="", server_default="")
    files_removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class DataSource(IdMixin, TimestampMixin, Base):
    __tablename__ = "ftlabs_sources"
    engagement_id: Mapped[str] = mapped_column(String(64), index=True)
    descriptor: Mapped[dict] = mapped_column(JSONType, default=dict)
    licence: Mapped[str] = mapped_column(String(80))
    licence_note: Mapped[str] = mapped_column(Text, default="", server_default="")
    consent: Mapped[dict] = mapped_column(JSONType, default=dict)  # {by, basis, at, training_location}
    # active | needs_confirm (a person must confirm the rights again) | withdrawn
    status: Mapped[str] = mapped_column(String(16), default="active", server_default="active")
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    stored_bytes: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # 0: no file stored through Agora
    ip_title_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    added_by: Mapped[str] = mapped_column(String(64))
    confirmed_by: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)


class Card(IdMixin, TimestampMixin, Base):
    __tablename__ = "ftlabs_cards"
    engagement_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # dataset | model
    version: Mapped[int] = mapped_column(Integer, default=1)
    content: Mapped[dict] = mapped_column(JSONType, default=dict)
    author_id: Mapped[str] = mapped_column(String(64))


class EvalLink(IdMixin, TimestampMixin, Base):
    """One House Exam run that people linked to one exact trained model. House Exam does not measure which weights
    answered, so the link is a statement by two people: one from the group and one from the lab. It counts once the
    second side confirmed it."""
    __tablename__ = "ftlabs_evals"
    engagement_id: Mapped[str] = mapped_column(String(64), index=True)
    run_id: Mapped[str] = mapped_column(String(64))
    job_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    weights_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    terms_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    exam_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    recorded_by: Mapped[str] = mapped_column(String(64), default="", server_default="")
    recorded_side: Mapped[str] = mapped_column(String(8), default="group", server_default="group")  # group | lab
    status: Mapped[str] = mapped_column(String(12), default="waiting", server_default="waiting")  # | confirmed | refused
    answered_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    answer_note: Mapped[str] = mapped_column(Text, default="", server_default="")
    score: Mapped[float] = mapped_column(Float)
    passed: Mapped[bool] = mapped_column(default=False)


class TrainingJob(IdMixin, TimestampMixin, Base):
    __tablename__ = "ftlabs_jobs"
    engagement_id: Mapped[str] = mapped_column(String(64), index=True)
    spec: Mapped[dict] = mapped_column(JSONType, default=dict)
    estimate: Mapped[dict] = mapped_column(JSONType, default=dict)
    sources: Mapped[list] = mapped_column(JSONType, default=list, server_default="[]")  # [{source_id, sha256}]
    terms_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    backend: Mapped[str] = mapped_column(String(16), default="", server_default="")
    practice: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())  # nothing useful is trained
    backend_ref: Mapped[str] = mapped_column(String(120), default="")
    result: Mapped[dict] = mapped_column(JSONType, default=dict)  # metrics, files {name: {size, sha256}}, weights_sha256
    # queued | running | succeeded | failed | cancelled | removed (permission for its data was withdrawn)
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    progress: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # percent
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    failure_code: Mapped[str] = mapped_column(String(32), default="", server_default="")
    lease_owner: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    submitted_by: Mapped[str] = mapped_column(String(64))


class Handover(IdMixin, TimestampMixin, Base):
    __tablename__ = "ftlabs_handovers"
    __table_args__ = (Index("uq_ftlabs_handovers_engagement", "engagement_id", unique=True),)
    engagement_id: Mapped[str] = mapped_column(String(64), index=True)
    job_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    weights_sha256: Mapped[str] = mapped_column(String(64))
    owners: Mapped[list] = mapped_column(JSONType, default=list)
    ip_title_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # registered | unavailable (ownership records are switched off) | failed (can be tried again)
    registration: Mapped[str] = mapped_column(String(16), default="unavailable", server_default="unavailable")
    unlinked_sources: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    recorded_by: Mapped[str] = mapped_column(String(64))
    note: Mapped[str] = mapped_column(Text, default="")


class HistoryEntry(IdMixin, TimestampMixin, Base):
    """What happened in an engagement, when and by whom (the timeline members and staff see)."""
    __tablename__ = "ftlabs_history"
    engagement_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(32))
    actor_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    note: Mapped[str] = mapped_column(Text, default="")
