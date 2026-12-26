from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin


class SSKey(Base, IdMixin, TimestampMixin):
    """One Ed25519 public key a member registered (base64 of the 32 raw bytes), with its history: at most one key per
    member is current (`retired_at` empty). The private key never reaches Agora."""

    __tablename__ = "signedskills_keys"
    __table_args__ = (Index("uq_signedskills_keys_current", "user_id", unique=True,
                            postgresql_where=text("retired_at IS NULL"), sqlite_where=text("retired_at IS NULL")),)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    public_key: Mapped[str] = mapped_column(String(128), unique=True)
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # replaced (old signatures stay good) | stopped (same) | compromised (signatures made with it no longer count)
    retired_reason: Mapped[str] = mapped_column(String(16), default="", server_default="")


class SSSkill(Base, IdMixin, TimestampMixin):
    __tablename__ = "signedskills_skills"
    author_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(120), index=True)


class SSVersion(Base, IdMixin, TimestampMixin):
    __tablename__ = "signedskills_versions"
    __table_args__ = (UniqueConstraint("skill_id", "version"),)
    skill_id: Mapped[str] = mapped_column(ForeignKey("signedskills_skills.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(String(2000), default="")
    content: Mapped[dict] = mapped_column(JSONType)  # canonical package, see packages.py
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    # draft | published | revoked
    status: Mapped[str] = mapped_column(String(16), default="draft", index=True)
    # Set once, when Agora countersigned it. Empty = never public: only its author may see it, whatever its status.
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    scan: Mapped[dict] = mapped_column(JSONType, default=dict)
    # The results that count for publishing. Frozen when published; later runs go to `recheck_results`.
    test_results: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    tests_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    test_runs: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    recheck_results: Mapped[dict | None] = mapped_column(JSONType, nullable=True)


class SSSignature(Base, IdMixin, TimestampMixin):
    __tablename__ = "signedskills_signatures"
    __table_args__ = (UniqueConstraint("version_id", "signer_id", "kind"),)
    version_id: Mapped[str] = mapped_column(String(64), index=True)
    signer_id: Mapped[str] = mapped_column(String(64), index=True)  # "agora" for the countersignature
    kind: Mapped[str] = mapped_column(String(16))  # author | endorse | agora
    signature: Mapped[str] = mapped_column(Text)
    public_key: Mapped[str] = mapped_column(String(128))
    # SSKey.id of the member key used, or Agora's key id for the countersignature.
    key_id: Mapped[str] = mapped_column(String(64), default="", server_default="", index=True)
    statement: Mapped[dict | None] = mapped_column(JSONType, nullable=True)  # exactly what was signed


class SSInstall(Base, IdMixin, TimestampMixin):
    """One skill (at one version) in one place. Removing it deletes the row."""

    __tablename__ = "signedskills_installs"
    __table_args__ = (UniqueConstraint("skill_id", "target_kind", "target_id", name="uq_signedskills_installs_target"),)
    skill_id: Mapped[str] = mapped_column(String(64))
    version_id: Mapped[str] = mapped_column(String(64), index=True)
    target_kind: Mapped[str] = mapped_column(String(16))  # group | agent
    target_id: Mapped[str] = mapped_column(String(64), index=True)
    installed_by: Mapped[str] = mapped_column(String(64), index=True)  # empty once that member left Agora


class SSRevocation(Base, IdMixin, TimestampMixin):
    """Outlives the skill it names (an author who deletes their account takes the skill text along)."""

    __tablename__ = "signedskills_revocations"
    version_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    sha256: Mapped[str] = mapped_column(String(64), default="", server_default="")
    code: Mapped[str] = mapped_column(String(24), default="author", server_default="author")  # see revocations.CODES
    revoked_by: Mapped[str] = mapped_column(String(64))  # empty once that member left Agora
    reason: Mapped[str] = mapped_column(String(1000), default="")
