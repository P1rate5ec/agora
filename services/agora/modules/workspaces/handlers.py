"""Startup wiring: vote actions, side effects and event handlers."""
from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from agora.core import sideeffects
from agora.core.events import subscribe

from . import ending, governed, provision  # noqa: F401  (registers the create and wipe side effects)
from . import states as _states

log = logging.getLogger("agora.workspaces")
STORAGE_EFFECT = "workspaces.destroy_storage"
POLICY_EFFECT = "workspaces.sync_network_policy"

governed.governance()  # registers the vote actions when governance is there; without it group admins decide


@subscribe("group.member_left")
def _member_left(db: Session, payload: dict) -> None:
    """A member left: their devices, key, cost share, sponsorships, export requests and enrolment codes."""
    from . import people

    people.member_left(db, payload["group_id"], payload["user_id"])


@subscribe("group.role_changed")
def _role_changed(db: Session, payload: dict) -> None:
    from . import people

    if payload.get("role") != "admin":
        people.admin_demoted(db, payload["group_id"], payload["user_id"])


@subscribe("user.banned")
def _banned(db: Session, payload: dict) -> None:
    """A banned account keeps nothing that still opens a group's server."""
    from . import devices

    devices.revoke_for(db, payload["user_id"], None, "account_banned")


@subscribe("user.deleted")
def _deleted(db: Session, payload: dict) -> None:
    from . import people

    people.erase(db, payload["user_id"])


@subscribe("workspaces.state_changed")
def _state_changed(db: Session, payload: dict) -> None:
    from . import people
    from .models import Workspace

    wid, frm, to = payload["workspace_id"], payload.get("from"), payload.get("to")
    if to in _states.FINISHED_STATES:
        ws = db.get(Workspace, wid)
        if ws is not None:
            people.finished(db, ws)
        sideeffects.enqueue(db, STORAGE_EFFECT, {"workspace_id": wid}, key=f"workspaces:storage:{wid}")
    if to == "active" and frm in ("provisioning", "enrolling"):  # a group is on the network now
        sideeffects.enqueue(db, POLICY_EFFECT, {"group_id": payload.get("group_id")}, key=f"workspaces:network:{wid}")


@sideeffects.handler(STORAGE_EFFECT)
def _destroy_storage(db: Session, payload: dict) -> None:
    """The shared storage that Agora keeps for a workspace goes with it. An error is retried by the outbox."""
    from .storage import get_storage

    n = get_storage().destroy(payload["workspace_id"])
    log.info("workspace %s ended: storage removed (%d objects)", payload["workspace_id"], n)


@sideeffects.handler(POLICY_EFFECT)
def _sync_policy(db: Session, payload: dict) -> None:
    from . import ownserver

    ownserver.sync_policy(db)
