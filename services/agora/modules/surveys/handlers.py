from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.events import subscribe

from . import api, billing, contested


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    uid = payload.get("user_id")
    if uid:
        api.delete_user_data(db, uid)


@subscribe("payments.order_paid")
def on_order_paid(db: Session, payload: dict[str, Any]) -> None:
    purpose = str(payload.get("purpose") or "")
    if purpose.startswith(billing.PURPOSE):
        billing.card_paid(db, purpose[len(billing.PURPOSE):], str(payload.get("payer_user_id") or ""))


@subscribe("payments.order_disputed")
def on_order_disputed(db: Session, payload: dict[str, Any]) -> None:
    purpose = str(payload.get("purpose") or "")
    if purpose.startswith(billing.PURPOSE):
        contested.on_dispute(db, purpose[len(billing.PURPOSE):], str(payload.get("wallet_id") or ""),
                             str(payload.get("state") or ""))
