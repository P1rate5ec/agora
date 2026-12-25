from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin


class ScoreProposal(IdMixin, TimestampMixin, Base):
    __tablename__ = "score_proposals"
    model_group_id: Mapped[str] = mapped_column(String(64), index=True)
    data_group_id: Mapped[str] = mapped_column(String(64), index=True)
    pair_key: Mapped[str] = mapped_column(String(140), index=True)
    proposed_by: Mapped[str] = mapped_column(String(64))
    asked_by: Mapped[str | None] = mapped_column(String(64), nullable=True)  # the proposer's group id
    title: Mapped[str] = mapped_column(String(200))
    metrics: Mapped[list] = mapped_column(JSONType, default=list)
    sheet_schema: Mapped[dict] = mapped_column(JSONType, default=dict)
    visibility: Mapped[str] = mapped_column(String(16), default="parties")  # parties | public
    # proposed -> open -> scored -> released -> wiped ; or rejected / cancelled / expired / failed
    status: Mapped[str] = mapped_column(String(16), default="proposed", index=True)
    approvals: Mapped[dict] = mapped_column(JSONType, default=dict)  # group_id -> user_id
    session_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    manifests: Mapped[dict] = mapped_column(JSONType, default=dict)  # group_id -> item count (sealed in neutralground)
    # group_id -> [{"name", "sha256", "staged"}]: each side sees only its own list
    files: Mapped[dict] = mapped_column(JSONType, default=dict)
    attempts: Mapped[int] = mapped_column(Integer, default=0)  # every run, also those that gave no valid sheet
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sheet: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    sheet_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    export_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    price_minor: Mapped[int] = mapped_column(Integer, default=0)
    currency: Mapped[str] = mapped_column(String(8), default="USD")
    deal_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
