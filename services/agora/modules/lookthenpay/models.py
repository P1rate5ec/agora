"""Look, Then Pay tables. Agora stores hashes, claims and pass/fail results here; never the file or the key (the key is
a sealed payload in the seal module, the encrypted file is on disk: held.py)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin


class LtpListing(IdMixin, TimestampMixin, Base):
    __tablename__ = "lookthenpay_listings"

    seller_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(200))
    descriptor: Mapped[dict] = mapped_column(JSONType, default=dict)  # description, kind, licence, file_name, file_size
    assertions: Mapped[list] = mapped_column(JSONType, default=list)  # [{id, kind, params}] machine-checkable
    artifact_sha256: Mapped[str] = mapped_column(String(64))
    price_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(8), default="USD")
    state: Mapped[str] = mapped_column(String(16), default="listed", index=True)  # listed | withdrawn
    search_text: Mapped[str] = mapped_column(Text, default="", server_default="")  # lower-case title + description
    # changes with every edit, so a buyer never buys terms they have not seen
    revision: Mapped[int] = mapped_column(default=1, server_default="1")


class LtpPurchase(IdMixin, TimestampMixin, Base):
    __tablename__ = "lookthenpay_purchases"

    listing_id: Mapped[str] = mapped_column(String(64), index=True)
    buyer_id: Mapped[str] = mapped_column(String(64), index=True)
    seller_id: Mapped[str] = mapped_column(String(64), index=True)
    # awaiting_deposit -> deposited (file held and proven, deal created, seller signed) -> exchanged
    #        |                 |-> refunded (a claim failed, a side walked away, or time ran out after payment)
    #        |                 |-> exchange_failed: atomic step rolled back; retry (idempotent) or abandon (refund)
    #        '-> cancelled | expired (nothing was paid)
    state: Mapped[str] = mapped_column(String(24), default="awaiting_deposit", index=True)
    deal_id: Mapped[str | None] = mapped_column(String(64), index=True)
    milestone_id: Mapped[str | None] = mapped_column(String(64))
    key_seal_id: Mapped[str | None] = mapped_column(String(64))
    ground_session_id: Mapped[str | None] = mapped_column(String(64))
    ciphertext_location: Mapped[str | None] = mapped_column(Text)  # unused since the package is held by Agora
    results: Mapped[dict] = mapped_column(JSONType, default=dict)  # {assertion_id: bool} only
    error: Mapped[str | None] = mapped_column(String(300))
    terms: Mapped[dict | None] = mapped_column(JSONType, nullable=True)  # the listing as it was when the buyer asked
    arbiter_id: Mapped[str | None] = mapped_column(String(64))
    package_sha256: Mapped[str | None] = mapped_column(String(64))  # of the encrypted file
    package_size: Mapped[int | None] = mapped_column(BigInteger)
    history: Mapped[list | None] = mapped_column(JSONType, nullable=True)  # [{at, step}]
    funded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    wiped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # file and unused key are gone
