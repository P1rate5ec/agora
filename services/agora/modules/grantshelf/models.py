"""Grant Shelf tables. Documents are client-side encrypted (agora-vault/v1); the server holds ciphertext only."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text, false
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin
from agora.core.ids import utcnow


class GrantApplication(Base, IdMixin, TimestampMixin):
    __tablename__ = "grantshelf_applications"

    lender_id: Mapped[str] = mapped_column(String(64), index=True)
    funder: Mapped[str] = mapped_column(String(200), index=True)
    scheme: Mapped[str] = mapped_column(String(200), index=True)
    year: Mapped[int] = mapped_column(Integer)
    field: Mapped[str] = mapped_column(String(200), index=True)
    outcome: Mapped[str] = mapped_column(String(16))  # funded | not_funded
    score_band: Mapped[str | None] = mapped_column(String(100), nullable=True)
    audience: Mapped[dict] = mapped_column(JSONType, default=dict)  # {"scope": everyone|connections|field|career_stage, ...}
    status: Mapped[str] = mapped_column(String(16), default="active")  # active | withdrawn
    # what searchers and borrowers learn about the lender: "anonymous" (nothing) or "pen_name" (pen name and badges)
    show_lender: Mapped[str] = mapped_column(String(16), default="anonymous", server_default="anonymous")


class GrantDoc(Base, IdMixin, TimestampMixin):
    __tablename__ = "grantshelf_docs"

    application_id: Mapped[str] = mapped_column(String(64), index=True)
    part: Mapped[str] = mapped_column(String(24))  # full_text | aims_page | reviewer_summary
    ciphertext: Mapped[str] = mapped_column(Text)
    nonce: Mapped[str] = mapped_column(String(32))
    owner_wrapped_key: Mapped[dict] = mapped_column(JSONType)
    # Salted commitment to the text (vault "hmac-sha256-salted/v2"); the salt is only inside encrypted_meta. Rows from
    # before the column are "sha256": an unkeyed hash of the text.
    sha256: Mapped[str] = mapped_column(String(64))
    commit_alg: Mapped[str] = mapped_column(String(40), default="hmac-sha256-salted/v2", server_default="sha256")
    encrypted_meta: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    seal_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    redaction_confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class GrantLoan(Base, IdMixin, TimestampMixin):
    __tablename__ = "grantshelf_loans"

    application_id: Mapped[str] = mapped_column(String(64), index=True)
    lender_id: Mapped[str] = mapped_column(String(64), index=True)
    borrower_id: Mapped[str] = mapped_column(String(64), index=True)
    part: Mapped[str] = mapped_column(String(24))
    message: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="requested")  # requested | approved | declined | revoked | cancelled | returned
    wrapped_key: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    watermark_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    terms_accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    thanked: Mapped[bool] = mapped_column(default=False)
    thanks_note: Mapped[str] = mapped_column(Text, default="", server_default="")  # private, to the lender only
    borrower_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)  # vault key it was wrapped to
    doc_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)  # the version of the text that was lent
    # asked by somebody the lender had blocked: the lender never sees it, the borrower is not told (service.py, top)
    held: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    borrower_card: Mapped[dict | None] = mapped_column(JSONType, nullable=True)  # {fields, career_stage} when asking


class GrantAccess(Base, IdMixin):
    __tablename__ = "grantshelf_access_log"

    loan_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(32))  # view | denied_<state> | denied_terms | denied_unavailable
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
