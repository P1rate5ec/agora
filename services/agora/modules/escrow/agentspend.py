"""The spending allowance of an AI agent that drafted a deal (passport module).

`authorize` asks passport whether the agent may start a deal of this size. Passport reserves the amount against the
agent's daily and monthly limits and names the reservation (`spend_id`); it is kept in `deal.meta.agent_spend`. When the
deal ends without the seller being paid (cancelled, or everything went back to the buyer) the reservation is given back,
once. Older passport versions take no `currency` and may answer without a `spend_id`: both work, there is then simply
nothing to give back."""
from __future__ import annotations

import inspect
import logging
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from agora.core import sideeffects
from agora.core.errors import Forbidden
from agora.core.release_gate import FeatureUnavailable

from .models import EscrowDeal

log = logging.getLogger("agora.escrow")
RELEASE_KIND = "escrow.agent_spend_release"
OFF = (ImportError, AttributeError, FeatureUnavailable)
ASK_A_HUMAN = "an AI agent cannot open a paid deal on its own; a human must approve"
TOO_MUCH = "this agent's spending allowance does not cover this deal; a human must approve"


class AgentNeedsHuman(Forbidden):
    """The agent's allowance refused: the owner was asked. `approval_id` points at the pending passport approval."""

    def __init__(self, approval_id: str):
        super().__init__(TOO_MUCH)
        self.approval_id = approval_id


def _passport_agent_id(db: Session, agent_id: str) -> str:
    """Escrow knows the acting agent by its User id (the principal); passport's allowance is keyed by the agent id.
    passport.api.agent_id_for_user maps one to the other for bring-your-own AND built-in agents. Humans, unknown
    and ambiguous ids pass through unchanged, and passport denies them."""
    from agora.core.models import User

    user = db.get(User, agent_id)
    if user is None or not user.is_agent:
        return agent_id
    try:
        from agora.modules.passport import api as passport

        return passport.agent_id_for_user(db, agent_id) or agent_id
    except OFF:
        return agent_id


def _takes(fn: Any, name: str) -> bool:
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False
    return name in params or any(p.kind is p.VAR_KEYWORD for p in params.values())


def authorize(db: Session, agent_id: str, amount_minor: int, currency: str, purpose: str,
              counterparty_id: str | None = None) -> str | None:
    """Agent-initiated deals must pass passport.api.authorize_spend; without that module a human must act. Returns the
    id of the reservation, or None when passport names none."""
    try:
        from agora.modules.passport import api as passport

        fn = passport.authorize_spend
    except (ImportError, AttributeError) as exc:
        raise Forbidden(ASK_A_HUMAN) from exc
    extra = {"currency": currency} if _takes(fn, "currency") else {}
    try:
        res = fn(db, _passport_agent_id(db, agent_id), amount_minor, f"escrow:{purpose}:{currency}", counterparty_id,
                 **extra)
    except FeatureUnavailable as exc:
        raise Forbidden(ASK_A_HUMAN) from exc
    answer = res if isinstance(res, dict) else {"allowed": bool(res)}
    if answer.get("allowed") is True:
        return str(answer["spend_id"]) if answer.get("spend_id") else None
    if answer.get("needs_human") and answer.get("approval_id"):
        raise AgentNeedsHuman(str(answer["approval_id"]))
    raise Forbidden(TOO_MUCH)


def on_state(db: Session, deal: EscrowDeal) -> None:
    """The deal reached a new state: give the reservation back when nobody was, or will be, paid."""
    spend = (deal.meta or {}).get("agent_spend") or {}
    if not spend.get("id") or spend.get("released") or not _came_to_nothing(db, deal):
        return
    deal.meta = {**deal.meta, "agent_spend": {**spend, "released": True}}
    sideeffects.enqueue(db, RELEASE_KIND, {"deal_id": deal.id, "spend_id": spend["id"]},
                        key=f"escrow:agent_spend:{spend['id']}"[:200])


def _came_to_nothing(db: Session, deal: EscrowDeal) -> bool:
    if deal.state == "cancelled":
        return True
    if deal.state != "closed":
        return False
    from .base import milestones

    return all(m.state == "refunded" for m in milestones(db, deal.id))


@sideeffects.handler(RELEASE_KIND)
def _release(db: Session, payload: dict[str, Any]) -> None:
    """After commit; passport answers True once per reservation, so running it again changes nothing. While passport is
    switched off the row waits. A passport without `release_spend` has nothing to give back."""
    try:
        from agora.modules.passport import api as passport
    except ImportError:
        return
    fn = getattr(passport, "release_spend", None)
    if fn is None:
        return
    try:
        fn(db, payload["spend_id"])
    except FeatureUnavailable as exc:
        raise sideeffects.Held() from exc
    except HTTPException as exc:
        if exc.status_code != 404:
            raise
        log.info("the agent spend of deal %s is gone already", payload["deal_id"])
