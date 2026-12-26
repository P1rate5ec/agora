"""Members' devices on the group's private network, and cutting them off again.

A device is only `revoked` once the network said so. Until then it is `revoking` and every tick tries again, so an
ex-member's laptop does not stay on the network because the control server was down at that moment.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import BadRequest, Conflict, NotFound
from agora.modules.moderation import api as moderation

from . import mesh as meshmod
from . import states
from .models import MeshDevice, Workspace

log = logging.getLogger("agora.workspaces")
DEVICE_KEY_TTL = timedelta(minutes=15)
MAX_DEVICES_PER_MEMBER = 5
OPEN = ("pending", "active")
RECHECK = timedelta(hours=1)  # after a key expired, how long the tick still looks whether its device joined


def _expired(d: MeshDevice, now: datetime) -> bool:
    at = states.aware(d.key_expires_at)
    return d.state == "pending" and at is not None and at <= now


def _shown_state(d: MeshDevice, now: datetime) -> str:
    return "expired" if _expired(d, now) else d.state


def request_device_key(db: Session, ws: Workspace, user_id: str, label: str, now: datetime | None = None) -> dict:
    """A member asks for a key for their laptop or phone. Short-lived, single use; the secret is shown once."""
    from .ownserver import login_server

    now = now or datetime.now(UTC)
    groups.require_member(db, ws.group_id, user_id)
    if ws.state not in states.UP_STATES:
        raise Conflict("the workspace is not up")
    if ws.access == "public":
        raise Conflict("this server is not on the private network: open its address directly")
    label = " ".join((label or "").split())[:40] or "device"
    if not moderation.check_text(label)[0]:
        raise BadRequest("please choose another device name")
    states.lock(db, ws)  # two requests at once must not both take the last place
    live = db.scalar(select(func.count()).select_from(MeshDevice).where(
        MeshDevice.workspace_id == ws.id, MeshDevice.user_id == user_id, MeshDevice.kind == "device",
        or_(MeshDevice.state == "active", (MeshDevice.state == "pending") & (MeshDevice.key_expires_at > now))))
    if (live or 0) >= MAX_DEVICES_PER_MEMBER:
        raise Conflict("device limit reached; remove one first")
    provider = meshmod.get_mesh_provider()
    provider.ensure_group(ws.group_id)
    key = provider.create_key(ws.group_id, "device", DEVICE_KEY_TTL)
    dev = MeshDevice(workspace_id=ws.id, group_id=ws.group_id, user_id=user_id, kind="device", label=label,
                     key_id=key.id, key_expires_at=key.expires_at)
    db.add(dev)
    db.flush()
    dev.node_name = f"d-{dev.id[:12]}"
    states.audit(db, ws, "device_key_issued", user_id, {"device_id": dev.id})
    db.flush()
    return {"device_id": dev.id, "node_name": dev.node_name, "auth_key": key.key,
            "expires_at": key.expires_at.isoformat(), "login_server": login_server(), "hostname": ws.hostname,
            "single_use": True,
            "command": f"tailscale up --login-server={login_server()} --auth-key=<this key> "
                       f"--hostname={dev.node_name}",
            "note": "Shown once. It works for one device and expires in 15 minutes."}


def reconcile(db: Session, ws: Workspace) -> bool:
    """Mark devices that joined as `active`. False when the network did not answer (states may be out of date)."""
    rows = db.scalars(select(MeshDevice).where(MeshDevice.workspace_id == ws.id, MeshDevice.state == "pending")).all()
    if not rows:
        return True
    try:
        nodes = [n for n in meshmod.get_mesh_provider().list_nodes(ws.group_id) if not n.expired]
    except meshmod.MeshError as exc:
        log.warning("private network not reachable: %s", exc)
        return False
    for d in rows:
        if any(_is_node(d, n) for n in nodes):
            d.state = "active"
    db.flush()
    return True


def _is_node(d: MeshDevice, n: meshmod.MeshNode) -> bool:
    return bool(d.node_name and n.name == d.node_name) or bool(d.key_id and n.key_id == d.key_id)


def list_devices(db: Session, ws: Workspace, user_id: str) -> dict:
    """The caller's own devices; a group admin also gets the other members' (to remove a lost one)."""
    role = groups.require_member(db, ws.group_id, user_id).role
    fresh = reconcile(db, ws)
    now = datetime.now(UTC)
    rows = db.scalars(select(MeshDevice).where(
        MeshDevice.workspace_id == ws.id, MeshDevice.kind == "device",
        MeshDevice.state != "revoked").order_by(MeshDevice.created_at, MeshDevice.id)).all()

    def view(d: MeshDevice) -> dict:
        return {"id": d.id, "label": d.label, "node_name": d.node_name, "state": _shown_state(d, now)}

    out = {"devices": [view(d) for d in rows if d.user_id == user_id], "network_checked": fresh,
           "limit": MAX_DEVICES_PER_MEMBER}
    if role == "admin":
        out["others"] = [{**view(d), "user_id": d.user_id} for d in rows if d.user_id != user_id]
    return out


def revoke_device(db: Session, ws: Workspace, device_id: str, actor_id: str) -> str:
    d = db.get(MeshDevice, device_id)
    admin = groups.require_member(db, ws.group_id, actor_id).role == "admin"
    if d is None or d.workspace_id != ws.id or d.kind != "device":
        raise NotFound("device not found")
    if d.user_id != actor_id and not admin:
        groups.require_group_admin(db, ws.group_id, actor_id)
    if d.state != "revoked":
        _cut_off(db, [d])
        states.audit(db, ws, "device_revoked", actor_id, {"device_id": d.id})
    return d.state


def _cut_off(db: Session, rows: list[MeshDevice]) -> None:
    """Expire each device's key and node. One network listing per group."""
    now = datetime.now(UTC)
    for gid in {d.group_id for d in rows}:
        mine = [d for d in rows if d.group_id == gid]
        nodes: list[meshmod.MeshNode] | None = None
        provider = None
        try:
            provider = meshmod.get_mesh_provider()
            nodes = provider.list_nodes(gid)
        except Exception as exc:  # noqa: BLE001 - kept as `revoking` and retried
            log.error("private network not reachable, %d device(s) still to cut off: %s", len(mine), exc)
        for d in mine:
            ok = nodes is not None
            for step in _steps(provider, d, nodes or [], now):
                try:
                    step()
                except Exception as exc:  # noqa: BLE001
                    ok = False
                    log.error("device %s not cut off yet: %s", d.id, exc)
            d.state = "revoked" if ok else "revoking"
    db.flush()


def _steps(provider, d: MeshDevice, nodes: list[meshmod.MeshNode], now: datetime) -> list:
    if provider is None:
        return []
    out = [lambda n=n: provider.expire_node(n.id) for n in nodes if _is_node(d, n) and not n.expired]
    at = states.aware(d.key_expires_at)
    if d.key_id and (at is None or at > now):  # an expired key needs no call
        out.append(lambda: provider.expire_key(d.group_id, d.key_id))
    return out


def revoke_for(db: Session, user_id: str, group_id: str | None, reason: str) -> int:
    """Cut off every device of one person, in one group or everywhere. Returns how many."""
    q = select(MeshDevice).where(MeshDevice.user_id == user_id, MeshDevice.kind == "device", MeshDevice.state.in_(OPEN))
    if group_id is not None:
        q = q.where(MeshDevice.group_id == group_id)
    rows = list(db.scalars(q))
    if rows:
        _cut_off(db, rows)
    for d in rows:
        ws = db.get(Workspace, d.workspace_id)
        if ws is not None:
            states.audit(db, ws, "device_revoked", None, {"device_id": d.id, "reason": reason})
    return len(rows)


def revoke_all(db: Session, ws: Workspace) -> bool:
    """Everything of this workspace off the network: members' devices, the server, and a server node whose row was
    lost. True when the network confirmed it."""
    rows = list(db.scalars(select(MeshDevice).where(MeshDevice.workspace_id == ws.id,
                                                    MeshDevice.state.in_((*OPEN, "revoking")))))
    if not rows and ws.access != "mesh" and ws.provider != "own_server":
        return True
    _cut_off(db, rows)
    ok = all(d.state == "revoked" for d in rows)
    try:
        provider = meshmod.get_mesh_provider()
        for n in provider.list_nodes(ws.group_id):
            if not n.expired and meshmod.server_tag(ws.group_id) in n.tags and n.name.startswith(f"ws-{ws.id[:12]}"):
                provider.expire_node(n.id)
    except Exception as exc:  # noqa: BLE001
        ok = False
        log.error("network clean-up of workspace %s not finished: %s", ws.id, exc)
    return ok


def forget(db: Session, user_id: str) -> None:
    """Account deletion: drop the rows; one that is still being cut off keeps only what the network needs."""
    db.execute(delete(MeshDevice).where(MeshDevice.user_id == user_id, MeshDevice.state != "revoking"))
    db.execute(update(MeshDevice).where(MeshDevice.user_id == user_id).values(user_id="deleted", label="")
               .execution_options(synchronize_session="fetch"))


def sweep(db: Session, now: datetime, limit: int = 100) -> None:
    """Tick: finish cutting off devices the network did not confirm, and see which new ones joined."""
    rows = list(db.scalars(select(MeshDevice).where(MeshDevice.state == "revoking").limit(limit)))
    if rows:
        _cut_off(db, rows)
    ids = set(db.scalars(select(MeshDevice.workspace_id).where(
        MeshDevice.state == "pending", MeshDevice.key_expires_at > now - RECHECK).distinct().limit(limit)))
    for wid in ids:
        ws = db.get(Workspace, wid)
        if ws is not None and not reconcile(db, ws):
            return
