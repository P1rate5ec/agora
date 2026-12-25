from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.events import subscribe


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    uid = payload.get("user_id")
    if uid:
        from .api import delete_user_data

        delete_user_data(db, uid)


@subscribe("escrow.funded")
def on_funded(db: Session, payload: dict[str, Any]) -> None:
    from .lifecycle import on_deal_event

    on_deal_event(db, str(payload.get("deal_id") or ""), "funded")


@subscribe("escrow.cancelled")
def on_deal_cancelled(db: Session, payload: dict[str, Any]) -> None:
    from .lifecycle import on_deal_event

    on_deal_event(db, str(payload.get("deal_id") or ""), "cancelled")
