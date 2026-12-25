"""Blind Validation tables: ids and hashes of seals; the sealed contents live in the seal module."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin

# draft -> prediction_sealed -> lab_invited -> lab_accepted -> protocol_sealed -> protocol_agreed -> opened
#   protocol_agreed -> result_in -> opened   when only the team holds the key to its prediction (custody "team")
#   lab_invited -> prediction_sealed         declined, invitation withdrawn or out of time (another lab can be asked)
#   ... -> cancelled (team, before the experiment) | withdrawn (lab, during the experiment) | expired (no result in time)
ENDED = ("cancelled", "withdrawn", "expired")
OPEN_STATES = ("draft", "prediction_sealed", "lab_invited", "lab_accepted", "protocol_sealed", "protocol_agreed",
               "result_in")


class BvStudy(IdMixin, TimestampMixin, Base):
    __tablename__ = "blindvalidation_studies"

    team_id: Mapped[str] = mapped_column(String(64), index=True)  # the AI team's human lead (pays)
    title: Mapped[str] = mapped_column(String(200))
    field: Mapped[str] = mapped_column(String(100), default="")
    price_minor: Mapped[int] = mapped_column(BigInteger, default=0)  # 0 = unpaid
    currency: Mapped[str] = mapped_column(String(8), default="USD")
    state: Mapped[str] = mapped_column(String(24), default="draft", index=True)
    prediction_seal_id: Mapped[str | None] = mapped_column(String(64))
    # "agora": the server encrypts the prediction and opens it by itself when the result arrives.
    # "team": the browser encrypted it; the server holds ciphertext and a commitment until the team opens it.
    custody: Mapped[str] = mapped_column(String(8), default="agora", server_default="agora")
    commitment: Mapped[str | None] = mapped_column(String(64))
    opening_key: Mapped[str | None] = mapped_column(String(128))  # base64(key || salt); set only when opened
    prediction_sealed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    prediction_withheld: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    protocol_seal_id: Mapped[str | None] = mapped_column(String(64))
    protocol_sha256: Mapped[str | None] = mapped_column(String(64))
    protocol_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    change_request: Mapped[str] = mapped_column(Text, default="", server_default="")  # the lab's last request
    lab_id: Mapped[str | None] = mapped_column(String(64), index=True)
    invited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    past_lab_ids: Mapped[list] = mapped_column(JSONType, default=list, server_default="[]")
    team_terms_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # agreed to publication
    lab_terms_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deal_id: Mapped[str | None] = mapped_column(String(64), index=True)
    milestone_id: Mapped[str | None] = mapped_column(String(64))
    funded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    payment_state: Mapped[str | None] = mapped_column(String(16))  # released | pending | refunded | refund_pending
    result_seal_id: Mapped[str | None] = mapped_column(String(64))
    result_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    open_by: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome_seal_id: Mapped[str | None] = mapped_column(String(64))
    readings: Mapped[dict] = mapped_column(JSONType, default=dict, server_default="{}")  # role -> {reading, note}
    publish_consent: Mapped[dict] = mapped_column(JSONType, default=dict)  # {"team": bool, "lab": bool}
    publish_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published: Mapped[bool] = mapped_column(Boolean, default=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_note: Mapped[str] = mapped_column(Text, default="", server_default="")
    reminded_for: Mapped[str | None] = mapped_column(String(48))  # last deadline reminder sent (one per deadline)
