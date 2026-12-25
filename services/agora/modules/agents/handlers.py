"""Event subscriptions for the agents module. `on_user_deleted`, `on_owner_inactive`, `on_group_created` and
`on_ai_policy_changed` only record consent or remove data, and are safe to run while the module is switched off."""
from __future__ import annotations

from sqlalchemy.orm import Session

from agora.core.events import subscribe

from . import assistant, consent, lifecycle, prescreens, room_runs

BACKGROUND = (assistant._reply, prescreens._run, room_runs._run)  # imported here so every process can run them


@subscribe("chat.message")
def on_chat_message(db: Session, payload: dict) -> None:
    assistant.on_chat_message(db, payload)


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict) -> None:
    if payload.get("user_id"):
        lifecycle.erase_user(db, str(payload["user_id"]))


@subscribe("group.created")
def on_group_created(db: Session, payload: dict) -> None:
    """Audit N9: a group that allows AI from the start is readable from its creation (consent.ai_since)."""
    if payload.get("group_id"):
        consent.record_group_created(db, str(payload["group_id"]))


@subscribe("group.ai_policy_changed")
def on_ai_policy_changed(db: Session, payload: dict) -> None:
    """Audit N9: AI context is forward-only from the switch; members are told."""
    if payload.get("group_id") and payload.get("ai_policy"):
        consent.record_policy_change(db, str(payload["group_id"]), str(payload["ai_policy"]))


@subscribe("user.deactivated")
@subscribe("user.banned")
@subscribe("account.deletion_scheduled")
def on_owner_inactive(db: Session, payload: dict) -> None:
    if payload.get("user_id"):
        lifecycle.owner_inactive(db, str(payload["user_id"]))
