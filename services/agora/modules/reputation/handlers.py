"""Event subscriptions. Which events earn or undo Radiants is data (data/rules.json), not code.

Deliberately absent: any payments, escrow or purchase event. Nothing is for sale.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.events import subscribe

from . import rules, service


def on_rule_event(db: Session, payload: dict[str, Any]) -> None:
    event = payload.get("type", "")
    service.apply_event(db, event, {k: v for k, v in payload.items() if k != "type"})


for _event in rules.subscribed_events():
    subscribe(_event)(on_rule_event)


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    uid = payload.get("user_id")
    if uid:
        service.delete_user_data(db, uid)


# ---- Reddit-style votes (karma.py) ------------------------------------------------------------------------------
# questions.vote_changed {target_kind: question|post, target_id, question_id, author_id (null when anonymous),
#   voter_id, value, previous, anonymous, group_id, community}
# questions.status_changed {target_kind, target_id, status: visible|removed, removed_by}
# feed.like_changed {status_id, author_id, voter_id, on, is_reply}  (a Home like is an upvote)

@subscribe("questions.vote_changed")
def on_question_vote(db: Session, payload: dict[str, Any]) -> None:
    kind = "post" if payload.get("target_kind") == "question" else "comment"
    service.vote_changed(db, source="questions", kind=kind, item_id=str(payload.get("target_id") or ""),
                         voter_id=str(payload.get("voter_id") or ""), value=int(payload.get("value") or 0),
                         author_id=payload.get("author_id"), group_id=payload.get("group_id"),
                         anonymous=bool(payload.get("anonymous")))


@subscribe("questions.status_changed")
def on_question_status(db: Session, payload: dict[str, Any]) -> None:
    status = payload.get("status")
    if status in ("visible", "removed"):
        service.item_removed(db, "questions", str(payload.get("target_id") or ""), status == "removed")


@subscribe("feed.like_changed")
def on_home_like(db: Session, payload: dict[str, Any]) -> None:
    service.vote_changed(db, source="home", kind="comment" if payload.get("is_reply") else "post",
                         item_id=str(payload.get("status_id") or ""), voter_id=str(payload.get("voter_id") or ""),
                         value=1 if payload.get("on") else 0, author_id=payload.get("author_id"))
