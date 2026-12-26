"""Event and side-effect handlers: people and groups going away, and the work that runs after a commit."""
from __future__ import annotations

from sqlalchemy.orm import Session

from agora.core import sideeffects
from agora.core.events import subscribe

from . import people, runs, service
from .common import lock_session


@subscribe("group.member_left")
def on_member_left(db: Session, payload: dict) -> None:
    people.member_left(db, str(payload.get("group_id") or ""), str(payload.get("user_id") or ""))


@subscribe("group.role_changed")
def on_role_changed(db: Session, payload: dict) -> None:
    if payload.get("role") != "admin":
        people.lapse(db, str(payload.get("user_id") or ""), str(payload.get("group_id") or ""))


@subscribe("group.archived")
def on_group_archived(db: Session, payload: dict) -> None:
    people.group_gone(db, str(payload.get("group_id") or ""))


@subscribe("user.banned")
def on_user_banned(db: Session, payload: dict) -> None:
    people.lapse(db, str(payload.get("user_id") or ""))


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict) -> None:
    if payload.get("user_id"):
        people.delete_user_data(db, str(payload["user_id"]))


@sideeffects.handler(runs.RUN_KIND, isolated=True)
def run_program(db: Session, payload: dict) -> None:
    runs.execute(db, str(payload["run_id"]))


@sideeffects.handler(service.WIPE_KIND)
def wipe_room(db: Session, payload: dict) -> None:
    s = lock_session(db, str(payload["session_id"]))
    if s.status == "wiping":
        service.do_wipe(db, s, "system", s.wipe_reason or "closed")
