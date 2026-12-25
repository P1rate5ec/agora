from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.events import subscribe

from . import api, payment, privacy
from .models import Escalation, Expert


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    uid = payload.get("user_id")
    if uid:
        api.delete_user_data(db, uid)


@subscribe("user.banned")
@subscribe("user.deactivated")
def on_user_gone(db: Session, payload: dict[str, Any]) -> None:
    uid = payload.get("user_id")
    if uid:
        privacy.withdraw_user(db, uid)


@subscribe("moderation.blocked")
def on_blocked(db: Session, payload: dict[str, Any]) -> None:
    if payload.get("blocker_id") and payload.get("blocked_id"):
        privacy.asker_blocked(db, payload["blocker_id"], payload["blocked_id"])


def _by_deal(db: Session, deal_id: str | None) -> Escalation | None:
    if not deal_id:
        return None
    return db.execute(select(Escalation).where(Escalation.deal_id == deal_id)).scalars().first()


@subscribe("escrow.disputed")
def on_disputed(db: Session, payload: dict[str, Any]) -> None:
    esc = _by_deal(db, payload.get("deal_id"))
    if esc is None or esc.payment_state == "disputed":
        return
    esc.payment_state = "disputed"
    ex = db.execute(select(Expert).where(Expert.user_id == esc.claimed_by)).scalar_one_or_none()
    if ex is not None:
        ex.disputes_count += 1


@subscribe("escrow.released")
def on_released(db: Session, payload: dict[str, Any]) -> None:
    esc = _by_deal(db, payload.get("deal_id"))
    if esc is not None:
        esc.payment_state = "released"


def _release_reservation(db: Session, payload: dict[str, Any], why: str) -> None:
    esc = _by_deal(db, payload.get("deal_id"))
    if esc is not None:
        payment.release_reservation(db, esc, why)


@subscribe("escrow.cancelled")
def on_cancelled(db: Session, payload: dict[str, Any]) -> None:
    """The deal was cancelled later: the agent's reserved spend goes back to its allowance windows."""
    _release_reservation(db, payload, "deal cancelled")


@subscribe("escrow.refund_reason")
def on_refunded(db: Session, payload: dict[str, Any]) -> None:
    """A milestone was refunded to the buyer: nothing is paid, so the reservation goes back."""
    _release_reservation(db, payload, "deal refunded")


@subscribe("escrow.settled")
def on_settled(db: Session, payload: dict[str, Any]) -> None:
    """Settlement that ended in a refund (state "refunded"); a release keeps the reservation as real spend."""
    if payload.get("state") == "refunded":
        _release_reservation(db, payload, "deal settled as a refund")
