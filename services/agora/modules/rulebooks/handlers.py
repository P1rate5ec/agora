from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from agora.core.events import subscribe

from . import api, owners, service, titles, votes

log = logging.getLogger(__name__)

try:
    from agora.modules.governance import api as _gov

    _gov.register_action(service.GOV_ACTION, votes.on_vote_passed)
except ImportError:  # pragma: no cover - governance missing: adoption votes disabled
    log.warning("governance.api.register_action missing; rulebook votes disabled")


@subscribe("governance.vote_closed")
def on_vote_closed(db: Session, payload: dict) -> None:
    if payload.get("action") == service.GOV_ACTION and payload.get("proposal_id"):
        votes.on_vote_closed(db, payload["proposal_id"], bool(payload.get("passed")))


@subscribe("ipregistry.title_created")
def on_title_created(db: Session, payload: dict) -> None:
    if payload.get("title_id") and payload.get("group_id"):
        titles.record(db, payload["title_id"])


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict) -> None:
    if payload.get("user_id"):
        api.delete_user_data(db, payload["user_id"])


@subscribe("group.member_left")
def on_member_left(db: Session, payload: dict) -> None:
    if payload.get("group_id") and payload.get("user_id"):
        owners.record_exit(db, payload["group_id"], payload["user_id"])


@subscribe("group.member_joined")
def on_member_joined(db: Session, payload: dict) -> None:
    if payload.get("group_id") and payload.get("user_id"):
        owners.forget_exit(db, payload["group_id"], payload["user_id"])
