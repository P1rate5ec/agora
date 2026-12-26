"""Renting the server: exactly one per workspace, whatever crashes or times out.

1. `start_provisioning` only records the intent (state `provisioning`, label `agora-ws-<workspace id>`) in the caller's
   transaction and queues a side effect. Nothing is rented before that commit.
2. `prepare_create` (row lock) asks the provider for a server with that label and adopts it. If there is none, it
   stamps `create_attempted_at`, which is committed BEFORE the provider is asked to create.
3. `finish_create` creates and records the id. If the answer is unclear (timeout, provider 5xx) or the process dies,
   the stamp makes everybody wait SETTLE and look the label up again: a provider may list a new server late.
A clear refusal moves the workspace to `failed`; the paid period is kept for the retry, or refunded on ending.
"""
from __future__ import annotations

import logging
import os
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import sideeffects

from . import states
from .models import MeshDevice, Workspace, WorkspaceKey
from .providers import ProviderError, VpsProvider, get_provider
from .states import PERIOD

CREATE_EFFECT = "workspaces.create_instance"
IN_TICK = "workspaces.in_tick"  # db.info flag: `tick` calls the create steps itself, each after its own commit
SETTLE = timedelta(minutes=10)
SLOW = timedelta(hours=2)
CHECK_EVERY = timedelta(hours=1)
log = logging.getLogger("agora.workspaces")

# What members read when a server could not be started (never the provider's own words).
REASONS = {
    "provider_off": "The hosting provider is not set up on this Agora server.",
    "provider_refused": "The hosting provider refused the order.",
    "no_admin_key": "No current group admin has a key registered. An admin must add one first.",
    "network": "The private network could not be prepared.",
    "setup": "The setup files could not be prepared.",
    "paused": "Workspaces were switched off on this Agora server before the order was sent.",
    "server_missing": "The hosting provider says the server no longer exists.",
}


def recipients(db: Session, ws: Workspace) -> list[str]:
    """Public keys the server encrypts its recovery bundle to: current group admins only, never someone who left."""
    ok = set(states.admins(db, ws.group_id))
    rows = db.scalars(select(WorkspaceKey).where(WorkspaceKey.workspace_id == ws.id)
                      .order_by(WorkspaceKey.created_at, WorkspaceKey.id))
    return [k.age_recipient for k in rows if k.user_id in ok]


def instance_label(ws: Workspace) -> str:
    """Deterministic provider label (the idempotency key for renting this workspace's server)."""
    return f"agora-ws-{ws.id}"


def public_domain() -> str:
    return os.environ.get("AGORA_WORKSPACES_DOMAIN", "ws.agora.invalid")


def access_for(ws: Workspace) -> str:
    """`mesh` (default): the server joins the group's private network and opens nothing to the internet. `public`:
    AGORA_WORKSPACES_ACCESS=public, and servers set up by hand (days of delay: the one-time network key would expire)."""
    if os.environ.get("AGORA_WORKSPACES_ACCESS", "mesh") != "mesh" or ws.provider == "manual" or ws.os == "windows":
        return "public"
    return "mesh"


def _set_access(ws: Workspace) -> None:
    if not ws.access:
        from .ownserver import mesh_domain

        ws.access = access_for(ws)
        domain = mesh_domain() if ws.access == "mesh" else public_domain()
        ws.hostname = f"ws-{ws.id[:12]}.{domain}"


def _mesh_settings(db: Session, ws: Workspace) -> dict | None:
    """A one-time network key for the server. A network that does not answer fails the order: a server the group
    expects to be private is never opened to the internet instead."""
    if ws.access != "mesh":
        return None
    from . import mesh as meshmod
    from .ownserver import login_server

    provider = meshmod.get_mesh_provider()
    provider.ensure_group(ws.group_id)
    key = provider.create_key(ws.group_id, "server", timedelta(hours=1))
    node = f"ws-{ws.id[:12]}"
    db.add(MeshDevice(workspace_id=ws.id, group_id=ws.group_id, user_id=None, kind="server", label="server",
                      node_name=node, key_id=key.id, key_expires_at=key.expires_at, state="pending"))
    states.audit(db, ws, "mesh_key_issued", details={"kind": "server"})
    return {"login_server": login_server(), "node_name": node, "auth_key": key.key, "manage_firewall": True}


def _catalog_url() -> str:
    from agora.core.config import get_settings

    from .installs import catalog_url

    return catalog_url(os.environ.get("AGORA_PUBLIC_URL") or get_settings().public_base_url)


def _user_data(db: Session, ws: Workspace) -> str:
    if ws.os == "windows":
        return ""  # set up by the provider's operator; Agora's apps and setup files are for Linux
    from .templates import render_cloud_init

    return render_cloud_init(workspace_id=ws.id, template=ws.template, hostname=ws.hostname,
                             recipients=recipients(db, ws), upload_rules=list(ws.upload_rules or []),
                             access=ws.access, mesh=_mesh_settings(db, ws), installs=ws.installs or None,
                             catalog_url=_catalog_url(), agent_firewall=None if ws.agent_firewall else "off")


def start_provisioning(db: Session, ws: Workspace, now: datetime) -> None:
    ws.create_attempted_at = None
    ws.access = ""
    _set_access(ws)
    states.transition(db, ws, "provisioning", "provisioning_started", details={"provider": ws.provider})
    if ws.provider == "manual":  # only writes an operator task row, so it runs inline
        ensure_instance(db, ws, now)
        return
    if db.info.get(IN_TICK):
        return  # the tick runs the create steps right after this workspace's commit
    # `since`: the paid period starts when it was charged, not when the outbox gets to it.
    sideeffects.enqueue(db, CREATE_EFFECT, {"workspace_id": ws.id, "since": states.aware(now).isoformat()},
                        key=f"workspaces:create:{ws.id}")


def prepare_create(db: Session, ws: Workspace, now: datetime) -> bool:
    """True when `finish_create` should rent a server now (after a commit). A failed lookup raises ProviderError:
    nobody creates blind."""
    states.lock(db, ws)
    if ws.state != "provisioning" or ws.instance_id:
        return False
    try:
        provider = get_provider(ws.provider, db, ws.id)
    except ProviderError as exc:
        _failed(db, ws, "provider_off", exc)
        return False
    if not recipients(db, ws):
        _failed(db, ws, "no_admin_key")
        return False
    iid = provider.find_by_label(instance_label(ws))
    if iid:
        _record(db, ws, iid, now, "instance_adopted")
        return False
    at = states.aware(ws.create_attempted_at)
    if at is not None and abs(now - at) < SETTLE:
        return False  # somebody just asked: wait until the provider would surely list the result
    ws.create_attempted_at = now
    db.flush()
    return True


def finish_create(db: Session, ws: Workspace, now: datetime) -> str | None:
    states.lock(db, ws)
    if ws.state != "provisioning" or ws.instance_id:
        return ws.instance_id
    from .mesh import MeshError

    _set_access(ws)
    try:
        provider: VpsProvider = get_provider(ws.provider, db, ws.id)
        data = _user_data(db, ws)
    except ProviderError as exc:
        return _failed(db, ws, "provider_off", exc)
    except MeshError as exc:
        return _failed(db, ws, "network", exc)
    except (ValueError, OSError) as exc:
        return _failed(db, ws, "setup", exc)
    try:
        iid = provider.create_instance(ws.region, ws.plan, data, instance_label(ws), os_kind=ws.os)
    except ProviderError as exc:
        if exc.ambiguous:  # the server may exist: keep the stamp and look for it before doing anything else
            log.warning("workspace %s: unclear answer to a create (%s)", ws.id, exc)
            states.audit(db, ws, "create_unclear")
            db.flush()
            return None
        return _failed(db, ws, "provider_refused", exc)
    return _record(db, ws, iid, now, "instance_created")


def _record(db: Session, ws: Workspace, iid: str, now: datetime, action: str) -> str:
    states.audit(db, ws, action, details={"label": instance_label(ws)})
    ws.instance_id = iid
    ws.paid_until = now + PERIOD
    ws.checked_at = None
    db.flush()
    return iid


def ensure_instance(db: Session, ws: Workspace, now: datetime) -> str | None:
    """Both steps in the caller's transaction (manual provider and tests). Idempotent."""
    if prepare_create(db, ws, now):
        return finish_create(db, ws, now)
    return ws.instance_id


@sideeffects.handler(CREATE_EFFECT, isolated=True)
def _create_effect(db: Session, payload: dict) -> None:
    ws = db.get(Workspace, str(payload.get("workspace_id", "")))
    if ws is None:
        return
    now = datetime.now(UTC)
    try:
        since = states.aware(datetime.fromisoformat(str(payload["since"]))) or now
    except (KeyError, ValueError):
        since = now
    if prepare_create(db, ws, now):
        sideeffects.checkpoint(db)  # the stamp is committed before the provider is asked
        finish_create(db, ws, since)


def _failed(db: Session, ws: Workspace, reason: str, exc: Exception | None = None) -> None:
    log.warning("workspace %s create failed: %s (%s)", ws.id, reason, exc)
    from .devices import revoke_all

    revoke_all(db, ws)  # the one-time network key of the server that never came
    ws.billing_period = max(0, ws.billing_period - 1)  # the paid period (its charge row stays) is used by the retry
    ws.create_attempted_at = None
    states.transition(db, ws, "failed", "provision_failed", details={"reason": reason})
    states.notify_admins(db, ws, "workspaces.failed", "The workspace server could not be started",
                         f"{REASONS[reason]} Nothing more is charged. An admin can try again or end it.")


def server_lost(db: Session, ws: Workspace, now: datetime) -> None:
    """The provider no longer has the server (removed outside Agora). Stop charging; a retry uses the rest of the
    paid period."""
    ws.instance_id = None
    paid = states.aware(ws.paid_until)
    if paid is not None and paid > now:
        ws.billing_period = max(0, ws.billing_period - 1)
    ws.create_attempted_at = None
    states.transition(db, ws, "failed", "server_missing", details={"reason": "server_missing"})
    states.notify_admins(db, ws, "workspaces.failed", "The workspace server is gone",
                         f"{REASONS['server_missing']} Its files are gone with it unless you have a copy. "
                         "Agora stopped charging for it. An admin can set up a new server or end the workspace.")


def poll_new_server(db: Session, ws: Workspace, now: datetime) -> bool:
    """`provisioning` with an instance: True when it just came up."""
    st = get_provider(ws.provider, db, ws.id).get_status(ws.instance_id or "")
    if st.status == "running":
        ws.main_ip, ws.checked_at = st.main_ip, now
        states.transition(db, ws, "active", "provisioned")
        return True
    if st.status in ("destroyed", "failed"):
        server_lost(db, ws, now)
        return False
    started = (states.aware(ws.paid_until) or now) - PERIOD
    if ws.provider != "manual" and now - started > SLOW and not states.happened(db, ws, "provision_slow"):
        states.audit(db, ws, "provision_slow")
        states.notify_admins(db, ws, "workspaces.slow", "The workspace server is taking long to start",
                             "The hosting provider has not started it yet. Agora keeps checking.")
    return False


def check_still_there(db: Session, ws: Workspace, now: datetime) -> bool:
    """Once an hour: False when the provider says the server no longer exists. A provider that does not answer
    changes nothing."""
    at = states.aware(ws.checked_at)
    if not ws.instance_id or (at is not None and abs(now - at) < CHECK_EVERY):
        return True
    try:
        st = get_provider(ws.provider, db, ws.id).get_status(ws.instance_id)
    except ProviderError as exc:
        log.warning("workspace %s status check failed: %s", ws.id, exc)
        return True
    ws.checked_at = now
    if st.status != "destroyed":
        return True
    server_lost(db, ws, now)
    return False
