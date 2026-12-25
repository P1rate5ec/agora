"""Billing and the `tick(db, now)` job: moves every live workspace one step along the state machine (states.py).

Charges the group wallet once per 30-day period, warns, gives a grace period, then pauses (snapshot first, nothing is
deleted). Renting is in provision.py, the wipe in ending.py. `tick` gives each workspace its own savepoint and commit
(`jobs.each_item`), so one bad workspace never rolls back another's bookkeeping, and calls the provider to rent a
server only after the attempt itself is committed.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import Conflict

from . import devices, ending, provision, states
from .billing import balance, charge_period, ensure_wallet
from .models import Workspace, WorkspaceEvent
from .providers import ProviderError, get_provider
from .provision import CREATE_EFFECT, ensure_instance, instance_label, start_provisioning
from .states import FINISHED_STATES, LIVE_STATES, PERIOD, TRANSITIONS, audit, transition

__all__ = ["CREATE_EFFECT", "FINISHED_STATES", "LIVE_STATES", "TRANSITIONS", "audit", "balance", "charge_period",
           "ensure_instance", "ensure_wallet", "instance_label", "pause", "resume", "start_provisioning", "tick",
           "transition", "try_fund_and_start", "workspace_url"]

log = logging.getLogger("agora.workspaces")
LOW_BALANCE_WINDOW = timedelta(days=7)
UNFUNDED_AFTER = timedelta(days=60)  # an order nobody pays for is dropped (nothing was ever rented)
SNAPSHOT_PATIENCE = timedelta(days=1)  # after the grace period: how long a failing snapshot may hold up the pause


def workspace_url(ws: Workspace) -> str | None:
    """Where members open it. Inside the private network the traffic is already encrypted, so it is plain http."""
    if ws.state not in states.UP_STATES or ws.os == "windows":
        return None
    return f"{'http' if ws.access == 'mesh' else 'https'}://{ws.hostname}"


def _post_ready(db: Session, ws: Workspace) -> None:
    if ws.url_posted:
        return
    if ws.os == "windows":
        text = "The group's Windows server is running. The workspace page shows admins how to sign in."
    else:
        first = "\nOpen it from a device on the group's private network: add yours on the workspace page." \
            if ws.access == "mesh" else ""
        text = (f"Your group workspace is ready: {workspace_url(ws)}{first}\n"
                "Admins: download your encrypted keys from /.well-known/agora-keys/bundle.age and decrypt "
                "them on your own device. Agora cannot read this workspace.")
    try:
        groups.post_to_group(db, ws.group_id, text, topic="workspace")
        ws.url_posted = True
    except Exception:
        log.exception("could not post workspace link")


# ---- pause and resume -----------------------------------------------------------------------------------------------

def _snapshot_ready(db: Session, ws: Workspace) -> bool:
    """One snapshot per pause, found again by its exact description after a crash. True once it is complete."""
    provider = get_provider(ws.provider, db, ws.id)
    iid = ws.instance_id or ""
    text = f"agora-ws {ws.id} instance {iid} pause {ws.billing_period}"

    def mine():
        return next((s for s in provider.list_snapshots(iid) if s.description == text), None)

    snap = mine()
    if snap is None:
        provider.snapshot(iid, text)
        snap = mine()
    if snap is None:
        return False
    if snap.id not in (ws.snapshot_ids or []):
        ws.snapshot_ids = [*(ws.snapshot_ids or []), snap.id]
        db.flush()
    return snap.status == "complete"


def pause(db: Session, ws: Workspace, now: datetime) -> bool:
    """Snapshot FIRST, then halt. Never deletes anything. False: the snapshot is not finished, try again later."""
    saved = True
    if ws.instance_id:
        try:
            saved = _snapshot_ready(db, ws)
        except ProviderError as exc:
            log.warning("workspace %s snapshot failed: %s", ws.id, exc)
            saved = False
        late = now >= (states.aware(ws.grace_until) or now) + SNAPSHOT_PATIENCE
        if not saved and not (late and ws.provider != "manual"):  # an operator needs longer than a day
            return False
        get_provider(ws.provider, db, ws.id).halt(ws.instance_id)
    transition(db, ws, "paused", "paused", None, {"snapshots": len(ws.snapshot_ids or []), "snapshot_ok": saved})
    what = "A snapshot was taken; nothing was deleted." if saved else \
        "The hosting provider could not make a snapshot. The server is switched off with its files still on it."
    states.notify_members(db, ws, "workspaces.paused", "Workspace paused",
                          f"The wallet ran out after the grace period. {what} Top up the group wallet to resume.")
    return True


def resume(db: Session, ws: Workspace, now: datetime, actor_id: str | None = None) -> bool:
    """Pay for a new period and switch the server on again. False: the wallet does not cover it (or the provider no
    longer has the server, which moves the workspace to `failed`)."""
    states.lock(db, ws)
    if ws.state != "paused":
        raise Conflict("workspace is not paused")
    provider = get_provider(ws.provider, db, ws.id) if ws.instance_id else None
    if provider and provider.get_status(ws.instance_id).status == "destroyed":
        provision.server_lost(db, ws, now)
        return False
    if not charge_period(db, ws):
        return False
    if provider:
        provider.resume(ws.instance_id)
    ws.paid_until, ws.grace_until = now + PERIOD, None
    transition(db, ws, "active", "resumed", actor_id)
    states.notify_members(db, ws, "workspaces.resumed", "Workspace resumed", "It is starting again now." if
                          ws.os == "windows" else
                          "An admin must unlock the encrypted volume again with `agora-unlock`.")
    return True


# ---- the job ------------------------------------------------------------------------------------------

def try_fund_and_start(db: Session, ws: Workspace, now: datetime) -> None:
    if states.why_not_renewed(db, ws) is None and charge_period(db, ws):
        start_provisioning(db, ws, now)
    elif ws.state == "requested":
        transition(db, ws, "awaiting_funds", "awaiting_funds", details={"needed_minor": ws.monthly_price_minor})
        states.notify_admins(db, ws, "workspaces.awaiting_funds", "The workspace waits for money",
                             "The group wallet does not cover the first month yet. The server starts by itself once "
                             "it does.", skip=ws.created_by)


def _drop_unpaid_order(db: Session, ws: Workspace, now: datetime) -> bool:
    since = db.scalar(select(WorkspaceEvent.created_at).where(
        WorkspaceEvent.workspace_id == ws.id, WorkspaceEvent.to_state == "awaiting_funds")
        .order_by(WorkspaceEvent.created_at.desc()).limit(1)) or ws.created_at
    if now - (states.aware(since) or now) < UNFUNDED_AFTER:
        return False
    transition(db, ws, "ending", "order_expired")
    states.notify_admins(db, ws, "workspaces.order_expired", "The workspace order was dropped",
                         "The group wallet did not cover it for 60 days. No server was started and nothing was "
                         "charged. You can order a new one at any time.")
    ending.finish_wipe(db, ws, now)
    return True


def _billing(db: Session, ws: Workspace, now: datetime) -> None:
    paid_until = states.aware(ws.paid_until) or now
    if paid_until > now:
        _watch_balance(db, ws, now, paid_until)
        return
    stop = states.why_not_renewed(db, ws)
    if stop is None and charge_period(db, ws):
        ws.paid_until, ws.grace_until = paid_until + PERIOD, None
        if ws.state != "active":
            transition(db, ws, "active", "renewed")
        return
    if ws.state != "grace":
        ws.grace_until = max(paid_until, now - timedelta(days=1)) + timedelta(days=ws.grace_days)
        transition(db, ws, "grace", "grace_started", details={"grace_until": ws.grace_until.isoformat()}
                   | ({"reason": stop} if stop else {}))
        why = f"It is not renewed because {stop}. In" if stop else "Top up the group wallet. Otherwise in"
        states.notify_members(db, ws, "workspaces.grace", "Workspace payment overdue",
                              f"{why} {ws.grace_days} days the server is snapshotted and paused (never silently "
                              "deleted).")
    elif now >= (states.aware(ws.grace_until) or now):
        pause(db, ws, now)


def _watch_balance(db: Session, ws: Workspace, now: datetime, paid_until: datetime) -> None:
    if ws.state == "grace":  # paid in the meantime (resume or an admin's top-up)
        return
    bal = balance(db, ws)
    if ws.state == "active" and bal < ws.monthly_price_minor and paid_until - now <= LOW_BALANCE_WINDOW:
        if ws.low_balance_notified_period != ws.billing_period:
            ws.low_balance_notified_period = ws.billing_period
            transition(db, ws, "low_balance", "low_balance_reminder", details={"balance_minor": bal})
            states.notify_members(db, ws, "workspaces.low_balance", "Workspace wallet is low",
                                  "The group wallet does not cover next month's server. Please add your share.")
    elif ws.state == "low_balance" and bal >= ws.monthly_price_minor:
        transition(db, ws, "active", "balance_restored")


def tick_one(db: Session, ws: Workspace, now: datetime) -> None:
    if ws.provider == "own_server":  # no billing, no provider: heartbeats decide (ownserver.py)
        from . import ownserver

        ownserver.tick_one(db, ws, now)
    elif ws.state in ("requested", "awaiting_funds"):
        if ws.state == "requested" or not _drop_unpaid_order(db, ws, now):
            try_fund_and_start(db, ws, now)
    elif ws.state == "provisioning":
        if ws.instance_id and provision.poll_new_server(db, ws, now):
            _post_ready(db, ws)
            states.notify_admins(db, ws, "workspaces.ready", "The group workspace is ready",
                                 "The server is running. Open the workspace page for the link and the next steps.")
    elif ws.state == "ending":
        ending.finish_wipe(db, ws, now)
    elif ws.state == "paused":
        if states.why_not_renewed(db, ws) is None and balance(db, ws) >= ws.monthly_price_minor:
            resume(db, ws, now)
    elif ws.state in ("active", "low_balance", "grace") and provision.check_still_there(db, ws, now):
        _billing(db, ws, now)


def _needs_server(ws: Workspace | None) -> bool:
    return ws is not None and ws.state == "provisioning" and not ws.instance_id and ws.provider != "own_server"


def tick(db: Session, now: datetime | None = None) -> int:
    """Run billing and lifecycle for every live workspace. Safe to run as often as you like."""
    from agora.jobs import each_item

    now = now or datetime.now(UTC)
    ids = list(db.scalars(select(Workspace.id).where(Workspace.state.in_(LIVE_STATES)).order_by(Workspace.id)))
    for wid in ids:
        db.info[provision.IN_TICK] = True
        try:
            with each_item(db, f"workspace tick {wid}"):
                ws = db.get(Workspace, wid)
                if ws is not None:
                    states.lock(db, ws)
                    if ws.state in LIVE_STATES:
                        tick_one(db, ws, now)
        finally:
            db.info.pop(provision.IN_TICK, None)
        if not _needs_server(db.get(Workspace, wid)):
            continue
        go = False
        with each_item(db, f"workspace prepare {wid}"):  # committed before the provider is asked
            go = provision.prepare_create(db, db.get(Workspace, wid), now)
        if go:
            with each_item(db, f"workspace create {wid}"):
                provision.finish_create(db, db.get(Workspace, wid), now)
    with each_item(db, "workspace devices"):
        devices.sweep(db, now)
    db.flush()
    return len(ids)


def finish_ended(db: Session, now: datetime | None = None) -> int:
    """Finish what was already decided: destroy the servers of workspaces that a group ended, and cut off devices that
    were revoked. Runs while the module is off too (core.release.ALWAYS_JOBS). It never bills, rents or ends anything."""
    from agora.jobs import each_item

    now = now or datetime.now(UTC)
    ids = list(db.scalars(select(Workspace.id).where(Workspace.state == "ending").order_by(Workspace.id)))
    for wid in ids:
        with each_item(db, f"workspace wipe {wid}"):
            ending.finish_wipe(db, db.get(Workspace, wid), now)
    with each_item(db, "workspace devices"):
        devices.sweep(db, now)
    return len(ids)
