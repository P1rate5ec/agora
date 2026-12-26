"""Seal tables: sealed records, the append-only hash-chain log, stored timestamp proofs, people named in a release rule."""
from __future__ import annotations

from sqlalchemy import Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin


class Seal(Base, IdMixin, TimestampMixin):
    __tablename__ = "seal_seals"

    owner_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(64), index=True)
    # The sealed value: SHA-256 of the content, or (commit_alg) a salted commitment to it.
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    commit_alg: Mapped[str] = mapped_column(String(40), default="sha256", server_default="sha256")
    # The blinding code, encrypted under the server key, when the owner asked Agora to keep a copy. Owner only.
    salt_sealed: Mapped[str | None] = mapped_column(Text, nullable=True)
    # member = made on the Seals page (the member manages it here); system = made by another module (managed there).
    origin: Mapped[str] = mapped_column(String(16), default="system", server_default="system")
    meta: Mapped[dict] = mapped_column(JSONType, default=dict)
    # See policy.py: {"type", "approvers", "k", "not_before", "recipients"?, "inactive_days"?, ...} or None
    release_policy: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    approvals: Mapped[list] = mapped_column(JSONType, default=list)  # [{"user_id", "at"}]
    released_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    # Server-side envelope encryption (NOT end-to-end): AES-256-GCM, per-seal key wrapped by the server key.
    ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    nonce: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    wrapped_key: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    key_nonce: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    key_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    stamped_at: Mapped[str] = mapped_column(String(40))  # ISO time committed in the chain entry


class SealPerson(Base, IdMixin):
    """Who a member-made release rule names (approver | recipient), for "Shared with me" and data export."""

    __tablename__ = "seal_people"
    __table_args__ = (UniqueConstraint("seal_id", "user_id", "role"),)

    seal_id: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    role: Mapped[str] = mapped_column(String(16))


class ChainEntry(Base):
    """Append-only log. entry_hash = sha256("agora-seal-chain/v1|seq|prev_hash|sha256|seal_id|at")."""

    __tablename__ = "seal_chain"

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    seal_id: Mapped[str] = mapped_column(String(64), index=True)
    sha256: Mapped[str] = mapped_column(String(64))
    prev_hash: Mapped[str] = mapped_column(String(64), unique=True)
    at: Mapped[str] = mapped_column(String(40))
    entry_hash: Mapped[str] = mapped_column(String(64), unique=True)


class Proof(Base, IdMixin, TimestampMixin):
    __tablename__ = "seal_proofs"

    seal_id: Mapped[str] = mapped_column(String(64), index=True)
    method: Mapped[str] = mapped_column(String(32))  # local_chain | rfc3161 | opentimestamps | sandbox
    status: Mapped[str] = mapped_column(String(16), index=True, default="complete")  # complete | pending | failed | test
    data: Mapped[dict] = mapped_column(JSONType, default=dict)
    note: Mapped[str] = mapped_column(Text, default="")
