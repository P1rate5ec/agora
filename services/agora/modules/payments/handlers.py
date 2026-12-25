"""Event handlers, and the governance action that applies a split-plan change once the group votes it through."""
from __future__ import annotations

import logging
from typing import Any

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.orm import Session

from agora.core.events import subscribe

from . import inbox, lifecycle, splits  # noqa: F401  (inbox registers the payments.reconcile_checkout side effect)
from .schemas import PlanIn, PlanPatch

log = logging.getLogger("agora.payments")
GOV_ACTION = "payments_split_plan"


@subscribe("group.member_left")
def _on_member_left(db: Session, payload: dict[str, Any]) -> None:
    lifecycle.member_left(db, payload["group_id"], payload["user_id"])


@subscribe("group.archived")
def _on_group_archived(db: Session, payload: dict[str, Any]) -> None:
    lifecycle.group_archived(db, payload["group_id"])


@subscribe("user.deleted")
def _on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    lifecycle.account_deleted(db, payload["user_id"])


def apply_plan_proposal(db: Session, proposal: dict[str, Any]) -> dict[str, Any] | None:
    """Any member can put this action to a vote with a payload of their own, so it is checked like a request body. A change
    that no longer fits (someone left during the vote) is reported on the proposal instead of being applied."""
    data = proposal.get("payload") or {}
    try:
        return _apply(db, proposal, data)
    except ValidationError:
        return {"error": "the proposed plan is not valid"}
    except HTTPException as exc:
        return {"error": str(exc.detail)}


def _apply(db: Session, proposal: dict[str, Any], data: dict[str, Any]) -> dict[str, Any] | None:
    group_id = proposal["group_id"]
    if data.get("action") == "create":
        body = PlanIn.model_validate(data.get("plan") or {})
        plan = splits.create_plan(db, group_id, proposal.get("proposer_id") or "governance", **body.model_dump())
        return {"plan_id": plan.id}
    if data.get("action") in ("update", "cancel"):
        p = splits.get_plan(db, str(data.get("plan_id") or ""))
        if p.group_id != group_id:
            return {"error": "plan belongs to another group"}
        if data["action"] == "cancel":
            splits.cancel_plan(db, p)
        else:
            splits.update_plan(db, p, PlanPatch.model_validate(data.get("changes") or {}).model_dump(exclude_none=True))
        return {"plan_id": p.id}
    return {"error": "nothing to apply"}


def _register() -> None:
    try:
        from agora.modules.governance import api as gov
    except ImportError:
        return
    try:
        gov.register_action(GOV_ACTION, apply_plan_proposal)
    except AttributeError:
        log.warning("governance.api.register_action missing; plan votes disabled")


_register()
