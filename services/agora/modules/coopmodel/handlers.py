from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.events import subscribe

from . import api, exits, rounds, service, votes

_ACTIONS: dict[str, votes.Handler] = {
    "admit_member": service.h_admit_member, "start_round": rounds.h_start_round,
    "release_model": service.h_release_model, "license_outsider": service.h_license_outsider,
    "end_license": service.h_end_license, "distribute_revenue": service.h_distribute_revenue,
    "change_rulebook": service.h_change_rulebook, "dissolve": exits.h_dissolve,
}


def _register() -> None:
    from agora.modules.governance.api import register_action

    for action, apply in _ACTIONS.items():
        register_action(f"coopmodel_{action}", votes.counted(action, apply))


_register()


@subscribe("user.deleted")
def on_user_deleted(db: Session, payload: dict[str, Any]) -> None:
    uid = payload.get("user_id")
    if uid:
        api.delete_user_data(db, uid)


@subscribe("group.member_left")
def on_member_left(db: Session, payload: dict[str, Any]) -> None:
    """A representative left their own group or the council: the seat becomes empty and the group's admins are told."""
    exits.settle_group(db, str(payload.get("group_id") or ""))


@subscribe("group.archived")
def on_group_archived(db: Session, payload: dict[str, Any]) -> None:
    exits.settle_group(db, str(payload.get("group_id") or ""))


@subscribe("governance.vote_closed")
def on_vote_closed(db: Session, payload: dict[str, Any]) -> None:
    if payload.get("passed"):
        return  # the action handler has already recorded what happened
    d = votes.by_proposal(db, str(payload.get("proposal_id") or ""))
    if d is not None:
        votes.close_rejected(db, d)
