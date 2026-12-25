"""House Exam tables. Item content is never stored in plaintext here: see store.py."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin
from agora.core.ids import utcnow


class Exam(IdMixin, TimestampMixin, Base):
    __tablename__ = "houseexam_exams"
    group_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(200))
    created_by: Mapped[str] = mapped_column(String(64))
    canary: Mapped[str] = mapped_column(String(80))
    key_ref: Mapped[str] = mapped_column(String(120))
    store_kind: Mapped[str] = mapped_column(String(32), default="local")
    version: Mapped[int] = mapped_column(Integer, default=1)
    # providers the group approved to see items, e.g. ["builtin:standard", "endpoint:<id>", "group_server"]
    approved_providers: Mapped[list] = mapped_column(JSONType, default=list)
    current_model: Mapped[str] = mapped_column(String(200), default="")


class ExamItem(IdMixin, TimestampMixin, Base):
    __tablename__ = "houseexam_items"
    exam_id: Mapped[str] = mapped_column(ForeignKey("houseexam_exams.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # exact | numeric | rubric
    status: Mapped[str] = mapped_column(String(16), default="draft")  # draft | approved | rejected | retired
    version: Mapped[int] = mapped_column(Integer, default=1)
    supersedes: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_kind: Mapped[str] = mapped_column(String(32), default="manual")
    created_by: Mapped[str] = mapped_column(String(64))
    drafted_by_ai: Mapped[bool] = mapped_column(default=False)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    store_ref: Mapped[str] = mapped_column(String(200))  # "" once a rejected draft's text was erased


class ExamBlob(IdMixin, Base):
    """Local ExamStore backing table: AES-GCM ciphertext under the group's key."""
    __tablename__ = "houseexam_blobs"
    group_id: Mapped[str] = mapped_column(String(64), index=True)
    nonce: Mapped[bytes] = mapped_column(LargeBinary)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    key_ref: Mapped[str] = mapped_column(String(120))


class Endpoint(IdMixin, TimestampMixin, Base):
    """A model endpoint the group configured (OpenAI-compatible or Anthropic), reachable on the public internet."""
    __tablename__ = "houseexam_endpoints"
    group_id: Mapped[str] = mapped_column(String(64), index=True)
    label: Mapped[str] = mapped_column(String(120))
    api_style: Mapped[str] = mapped_column(String(16))  # openai | anthropic
    base_url: Mapped[str] = mapped_column(String(300))
    model: Mapped[str] = mapped_column(String(120))
    secret_env: Mapped[str] = mapped_column(String(120), default="")  # no longer read or written (see `secret`)
    secret: Mapped[str] = mapped_column(Text, default="")  # sealed with core.crypto.seal_secret; never returned
    created_by: Mapped[str] = mapped_column(String(64))
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ExamRun(IdMixin, TimestampMixin, Base):
    """status: queued | running | needs_grading | done | failed | cancelled."""
    __tablename__ = "houseexam_runs"
    exam_id: Mapped[str] = mapped_column(ForeignKey("houseexam_exams.id"), index=True)
    exam_version: Mapped[int] = mapped_column(Integer)
    model_label: Mapped[str] = mapped_column(String(200))
    provider: Mapped[str] = mapped_column(String(200))
    consent_by: Mapped[str] = mapped_column(String(64))
    consent: Mapped[dict] = mapped_column(JSONType, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="done", index=True)
    score: Mapped[float] = mapped_column(Float, default=0.0)  # 0 until the run is done
    ci_low: Mapped[float] = mapped_column(Float, default=0.0)
    ci_high: Mapped[float] = mapped_column(Float, default=0.0)
    # [{item_id, item_version, score|None, passed, graded_by, answer_ref}]; answer_ref points into the ExamStore
    results: Mapped[list] = mapped_column(JSONType, default=list)
    canary_leak: Mapped[bool] = mapped_column(default=False)
    note: Mapped[str] = mapped_column(Text, default="")
    plan: Mapped[list] = mapped_column(JSONType, default=list)  # [[item_id, version]] fixed when the run is queued
    ai_grading: Mapped[bool] = mapped_column(Boolean, default=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0)  # failures in a row on the current question
    next_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    self_reported: Mapped[bool] = mapped_column(Boolean, default=False)  # scores uploaded by a member
    confirmed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)


class ExamBundle(IdMixin, TimestampMixin, Base):
    """One download of the approved questions for the group's own server. Results must quote it, once."""
    __tablename__ = "houseexam_bundles"
    exam_id: Mapped[str] = mapped_column(ForeignKey("houseexam_exams.id"), index=True)
    exam_version: Mapped[int] = mapped_column(Integer)
    plan: Mapped[list] = mapped_column(JSONType, default=list)
    digest: Mapped[str] = mapped_column(String(64))
    issued_to: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_run_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
