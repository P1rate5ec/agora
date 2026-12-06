"""Vault tables. The server holds only ciphertext, wrapped keys and client-supplied hashes."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin
from agora.core.ids import utcnow


class VaultKey(Base, IdMixin, TimestampMixin):
    __tablename__ = "vault_keys"

    user_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    public_key: Mapped[str] = mapped_column(String(64))  # base64 X25519 public key
    alg: Mapped[str] = mapped_column(String(64), default="x25519-hkdf-sha256-aes256gcm")


class VaultEntry(Base, IdMixin, TimestampMixin):
    __tablename__ = "vault_entries"

    owner_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(32), default="idea")  # idea | data | draft | other
    ciphertext: Mapped[str] = mapped_column(Text)  # base64 AES-256-GCM ciphertext
    nonce: Mapped[str] = mapped_column(String(32))
    owner_wrapped_key: Mapped[dict] = mapped_column(JSONType)
    encrypted_meta: Mapped[dict | None] = mapped_column(JSONType, nullable=True)  # e.g. encrypted title
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    seal_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class VaultShare(Base, IdMixin, TimestampMixin):
    __tablename__ = "vault_shares"

    entry_id: Mapped[str] = mapped_column(String(64), index=True)
    owner_id: Mapped[str] = mapped_column(String(64), index=True)
    recipient_id: Mapped[str] = mapped_column(String(64), index=True)
    wrapped_key: Mapped[dict] = mapped_column(JSONType)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    watermark_id: Mapped[str] = mapped_column(String(64), index=True)
    view_only: Mapped[bool] = mapped_column(Boolean, default=True)


class VaultAccess(Base, IdMixin):
    __tablename__ = "vault_access_log"

    entry_id: Mapped[str] = mapped_column(String(64), index=True)
    share_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(32))  # view | denied_expired | denied_revoked
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
