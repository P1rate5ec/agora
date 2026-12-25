"""Ending a workspace: ask, confirm (vote, or the group's name), then wipe until the provider says it is gone.

A rented workspace goes to `ending` at once and stays there until the server and every snapshot are really gone; the
wipe runs after commit (side effect) and again on every tick, so a provider error, a crash or a slow operator never
leaves a paid server behind that Agora calls "wiped". A group's own machine is never wiped: ending it detaches it.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from agora.core import groups, sideeffects
from agora.core.errors import BadRequest, Conflict, Forbidden
from agora.core.models import GroupMember, User

from . import billing, governed, provision, states
from .models import Workspace
from .providers import ProviderError, get_provider

ACTION_END = "workspaces.end"
WIPE_EFFECT = "workspaces.wipe"
log = logging.getLogger("agora.workspaces")


def _vote_status(db: Session, ws: Workspace) -> str | None:
    if not ws.end_proposal_id:
        return None
    gov = governed.governance()
    if gov is None or not hasattr(gov, "vote_result"):
        return "open"
    try:
        return str(gov.vote_result(db, ws.end_proposal_id)["status"])
    except Exception:  # noqa: BLE001 - the proposal is gone or governance is off: no vote is running
        return "missing"


def end_info(db: Session, ws: Workspace) -> dict | None:
    """The open request to end this workspace, or None. A finished vote closes the request: when it
    passed, the wipe has begun, and if that was refused, an admin must be able to ask again."""
    if ws.end_requested_at is None:
        return None
    vote = _vote_status(db, ws)
    if vote not in (None, "open"):
        return None
    return {"requested_by": ws.end_requested_by, "requested_at": states.aware(ws.end_requested_at).isoformat(),
            "how": "vote" if ws.end_proposal_id else "name", "proposal_id": ws.end_proposal_id}


def request_end(db: Session, ws: Workspace, actor_id: str) -> dict:
    groups.require_group_admin(db, ws.group_id, actor_id)
    states.lock(db, ws)
    if ws.state in (*states.FINISHED_STATES, "ending"):
        raise Conflict("workspace already ended")
    open_req = end_info(db, ws)
    if open_req and open_req["how"] == "vote":
        raise Conflict("a vote about ending this workspace is already open")
    ws.end_requested_by, ws.end_requested_at, ws.end_proposal_id = actor_id, datetime.now(UTC), None
    states.audit(db, ws, "end_requested", actor_id)
    gov = governed.governance()
    if gov is not None:
        title = ("Disconnect the group's own server from Agora (nothing on it is deleted)"
                 if ws.provider == "own_server" else "End the workspace and wipe the server and all snapshots")
        proposal = gov.propose(db, ws.group_id, actor_id, ACTION_END, {"workspace_id": ws.id}, title)
        ws.end_proposal_id = proposal.get("id")
        db.flush()
        return {"status": "proposed", "proposal": proposal}
    db.flush()
    return {"status": "awaiting_confirmation",
            "confirm_with": f"POST /v1/workspaces/{ws.id}/end/confirm {{\"confirm\": \"{groups.get_group(db, ws.group_id).name}\"}}"}


def cancel_end(db: Session, ws: Workspace, actor_id: str) -> None:
    """Withdraw the request and its open vote."""
    groups.require_group_admin(db, ws.group_id, actor_id)
    states.lock(db, ws)
    if ws.state in (*states.FINISHED_STATES, "ending"):
        raise Conflict("the wipe has already started")
    if ws.end_requested_at is None:
        raise Conflict("nobody asked to end this workspace")
    gov = governed.governance()
    if gov is not None and ws.end_proposal_id:
        gov.cancel_proposal(db, ws.end_proposal_id, ACTION_END)
    ws.end_requested_by = ws.end_requested_at = ws.end_proposal_id = None
    states.audit(db, ws, "end_cancelled", actor_id)
    db.flush()


def confirm_end(db: Session, ws: Workspace, actor_id: str, confirm: str) -> None:
    groups.require_group_admin(db, ws.group_id, actor_id)
    if ws.end_requested_at is None:
        raise Conflict("ask to end the workspace first")
    if governed.governance() is not None:
        raise Forbidden("this group decides by vote; the wipe runs when the vote passes")
    if confirm != groups.get_group(db, ws.group_id).name:
        raise BadRequest("type the group's exact name to confirm the wipe")
    wipe(db, ws, actor_id, via="admin_confirmation")


def on_end_vote(db: Session, proposal: dict) -> dict:
    ws = db.get(Workspace, str((proposal.get("payload") or {}).get("workspace_id", "")))
    if ws is None or ws.group_id != proposal.get("group_id"):
        return {"ok": False, "error": "no such workspace in this group"}
    if ws.end_requested_at is None or ws.end_proposal_id != proposal.get("id"):
        return {"ok": False, "error": "the request to end the workspace was withdrawn"}
    wipe(db, ws, None, f"vote:{proposal.get('id')}")
    return {"ok": True}


def wipe(db: Session, ws: Workspace, actor_id: str | None, via: str) -> None:
    """Start destroying the server and every snapshot. Irreversible; only after explicit confirmation or a vote."""
    if ws.provider == "own_server":  # we never wipe a group's own machine: ending means detaching
        from . import ownserver

        ownserver.detach(db, ws, actor_id, via)
        return
    states.lock(db, ws)
    if ws.state in (*states.FINISHED_STATES, "ending"):
        return
    states.transition(db, ws, "ending", "ending_started", actor_id, {"via": via})
    sideeffects.enqueue(db, WIPE_EFFECT, {"workspace_id": ws.id}, key=f"workspaces:wipe:{ws.id}")


@sideeffects.handler(WIPE_EFFECT, isolated=True)
def _wipe_effect(db: Session, payload: dict) -> None:
    ws = db.get(Workspace, str(payload.get("workspace_id", "")))
    if ws is not None:
        finish_wipe(db, ws, datetime.now(UTC))


def finish_wipe(db: Session, ws: Workspace, now: datetime) -> bool:
    """One pass of the wipe; idempotent. True once everything is gone and the workspace is `ended`. A provider that
    does not answer leaves it `ending`: the next tick tries again."""
    states.lock(db, ws)
    if ws.state != "ending":
        return ws.state == "ended"
    if not _never_ordered(ws):
        try:
            if not _destroy_all(db, ws, now):
                return False
        except ProviderError as exc:
            log.warning("workspace %s wipe not finished: %s", ws.id, exc)
            return False
    refunded = billing.refund_unserved(db, ws)
    ws.instance_id, ws.snapshot_ids, ws.main_ip = None, [], None
    states.transition(db, ws, "ended", "wiped", None, {"refunded_minor": refunded})
    try:
        groups.post_to_group(db, ws.group_id, "The group workspace was ended and its server wiped.", topic="workspace")
    except Exception:
        log.exception("could not post wipe notice")
    return True


def _never_ordered(ws: Workspace) -> bool:
    return not ws.instance_id and not ws.snapshot_ids and ws.billing_period == 0 and ws.paid_until is None \
        and ws.create_attempted_at is None


def _destroy_all(db: Session, ws: Workspace, now: datetime) -> bool:
    provider = get_provider(ws.provider, db, ws.id)
    label = provision.instance_label(ws)
    iid = ws.instance_id or provider.find_by_label(label)  # rented but never recorded: found by its label
    if iid is None:
        at = states.aware(ws.create_attempted_at)
        if at is not None and abs(now - at) < provision.SETTLE:
            return False  # an order may still turn into a server
    else:
        ws.instance_id = iid
        ws.snapshot_ids = sorted({*(ws.snapshot_ids or []), *(s.id for s in provider.list_snapshots(iid))})
        db.flush()
        if provider.get_status(iid).status != "destroyed":
            provider.destroy(iid)
            if provider.get_status(iid).status != "destroyed":
                return False
    for sid in ws.snapshot_ids or []:
        provider.delete_snapshot(sid)
    if iid is not None:
        if provider.list_snapshots(iid):
            return False
        other = provider.find_by_label(label)
        if other and other != iid:  # a second server with our label must not survive the wipe either
            ws.instance_id = other
            db.flush()
            return False
    return True


def staff_end(db: Session, ws: Workspace, reason: str) -> None:
    """Agora staff may only end a rented workspace that nobody can end any more: no member is left in the group."""
    if states.members(db, ws.group_id):
        raise Conflict("this group still has members: they decide")
    if not reason.strip():
        raise BadRequest("say why")
    states.audit(db, ws, "staff_end", None, {"reason": "no members left"})
    wipe(db, ws, None, via="staff")


def needs_attention(db: Session, now: datetime, limit: int = 200) -> list[dict]:
    """For staff, ids and states only: renting or wiping that takes too long, failed servers, groups without people."""
    from .models import WorkspaceEvent

    left_at = GroupMember.left_at.is_(None)
    empty = ~select(GroupMember.id).join(User, User.id == GroupMember.user_id).where(
        GroupMember.group_id == Workspace.group_id, left_at, User.is_agent.is_(False)).exists()
    rows = db.execute(select(Workspace, empty).where(
        Workspace.state.in_(states.LIVE_STATES),
        or_(empty, Workspace.state.in_(("failed", "ending", "provisioning")))).order_by(Workspace.created_at)
        .limit(limit)).all()
    out = []
    for ws, nobody in rows:
        since = db.scalar(select(WorkspaceEvent.created_at).where(
            WorkspaceEvent.workspace_id == ws.id, WorkspaceEvent.to_state == ws.state)
            .order_by(WorkspaceEvent.created_at.desc()).limit(1)) or ws.created_at
        since = states.aware(since) or now
        # being wiped already (also when staff just asked for it), or on its way up: only when it takes too long
        fine = ("ending",) if nobody else ("ending", "provisioning")
        if ws.state in fine and now - since < provision.SLOW:
            continue
        out.append({"id": ws.id, "group_id": ws.group_id, "provider": ws.provider, "state": ws.state,
                    "since": since.isoformat(), "nobody_left": bool(nobody)})
    return out
