"""Event subscriptions."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.events import subscribe


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    uid = payload.get("user_id")
    if uid:
        from .api import delete_user_data

        delete_user_data(db, uid)


def _follow(db: Session, payload: dict[str, Any]) -> None:
    from . import endings, service
    from .models import LtpPurchase

    pid = db.scalar(select(LtpPurchase.id).where(LtpPurchase.deal_id == payload.get("deal_id")))
    if pid and payload.get("deal_id"):
        # nowait: escrow holds the deal here while a check locks purchase then deal; the sweep job catches up
        endings.settle(db, service.lock(db, pid, nowait=True))


@subscribe("escrow.funded")
def on_deal_funded(db: Session, payload: dict[str, Any]) -> None:
    _follow(db, payload)


@subscribe("escrow.cancelled")
def on_deal_cancelled(db: Session, payload: dict[str, Any]) -> None:
    _follow(db, payload)
