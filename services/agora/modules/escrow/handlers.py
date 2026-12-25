"""Event subscriptions: apply a governance dispute resolution to the escrow deal it concerns."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.events import subscribe

from . import holds, payout, webhooks  # noqa: F401 - register the escrow.* side-effect handlers


def _register_funding_vote() -> None:
    """`escrow_fund` group votes (Kimi C2): the only governance action that can authorise funding a deal."""
    try:
        from agora.modules.governance import api as governance
    except ImportError:
        return
    from .fundingvote import ACTION, on_vote_passed

    governance.register_action(ACTION, on_vote_passed)


_register_funding_vote()


@subscribe("governance.dispute_resolved")
def on_dispute_resolved(db: Session, payload: dict[str, Any]) -> None:
    if payload.get("subject_kind") != "escrow_deal":
        return
    from . import rulings

    rulings.on_ruling(db, payload["dispute_id"], payload)


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    uid = payload.get("user_id")
    if uid:
        from .api import delete_user_data

        delete_user_data(db, uid)
