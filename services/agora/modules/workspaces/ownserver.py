"""Bring-your-own-server workspaces (members' devices are in devices.py).

Lifecycle (provider `own_server`): enrolling -> active -> unreachable -> detached. No billing, no wallet.
The machine proves it holds its Ed25519 key at enrolment (proof of possession over the token hash) and signs every
heartbeat; Agora stores the PUBLIC key only. Detaching never touches data on the machine.

Agora verifies nothing about the machine or the group's declaration (who administers it, policy reference,
"attested environment"): it records what the group says. Whether a machine is acceptable for controlled-access data
is the group's institution's decision, not Agora's.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import logging
import math
import os
import secrets
from datetime import UTC, datetime, timedelta

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.modules.moderation import api as moderation

from . import devices, states
from . import mesh as meshmod
from .models import EnrolmentToken, MeshDevice, OwnServer, Workspace
from .states import LIVE_STATES, audit, transition
from .states import aware as _aware
from .templates import TEMPLATES

log = logging.getLogger("agora.workspaces")

TOKEN_TTL = timedelta(hours=1)
HEARTBEAT_INTERVAL = 300  # seconds; the install script uses the same value
MISSED_BEFORE_UNREACHABLE = 3
ENROL_GRACE = timedelta(hours=1)  # token used but no first heartbeat within this long -> enrolment failed
CLOCK_SKEW = timedelta(minutes=5)
MAX_SEQ = 2**31 - 1  # the column is a 32-bit integer
FLAG_PLATFORM_FEE = "AGORA_FLAG_OWN_SERVER_FEE"  # flat platform fee: OFF by default, needs legal review
DECLARATION_NOTICE = ("This is the group's own declaration. Agora does not verify it and does not certify any "
                      "machine, administrator, or institutional policy. Controlled-access data (for example NIH "
                      "controlled-access data) needs an environment your institution has approved.")


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


def parse_machine_key(value: str) -> tuple[Ed25519PublicKey, str]:
    try:
        raw = base64.b64decode(value, validate=True)
        if len(raw) != 32:
            raise ValueError
        return Ed25519PublicKey.from_public_bytes(raw), _b64(raw)
    except (ValueError, binascii.Error) as exc:
        raise BadRequest("machine public key must be base64 of a 32-byte Ed25519 key") from exc


def _verify(pub_b64: str, signature_b64: str, message: bytes) -> bool:
    try:
        pub, _ = parse_machine_key(pub_b64)
        pub.verify(base64.b64decode(signature_b64, validate=True), message)
        return True
    except (InvalidSignature, BadRequest, ValueError, binascii.Error):
        return False


def enrol_message(workspace_id: str, token_hash: str) -> bytes:
    return f"agora-enrol-v1\n{workspace_id}\n{token_hash}".encode()


def heartbeat_message(workspace_id: str, seq: int, ts: int, body: bytes) -> bytes:
    return f"agora-heartbeat-v1\n{workspace_id}\n{seq}\n{ts}\n{hashlib.sha256(body).hexdigest()}".encode()


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def mesh_domain() -> str:
    return os.environ.get("AGORA_MESH_DOMAIN", "mesh.agora.invalid")


def login_server() -> str:
    return os.environ.get("AGORA_HEADSCALE_PUBLIC_URL", "https://hs.agora.invalid")


def _clean_declaration(d: dict) -> dict:
    admin = str(d.get("administrator", "")).strip()[:200]
    if not admin:
        raise BadRequest("declare who administers the machine")
    policy = str(d.get("policy_reference", "")).strip()[:300]
    note = str(d.get("attestation_note", "")).strip()[:500]
    if not moderation.check_text(f"{admin}\n{policy}\n{note}")[0]:
        raise BadRequest("please reword the declaration")
    return {"administrator": admin, "policy_reference": policy,
            "attested_environment": bool(d.get("attested_environment", False)),
            "attestation_note": note, "notice": DECLARATION_NOTICE}


def get_own(db: Session, ws: Workspace) -> OwnServer:
    o = db.execute(select(OwnServer).where(OwnServer.workspace_id == ws.id)).scalar_one_or_none()
    if o is None:
        raise NotFound("not an own-server workspace")
    return o


def _issue_token(db: Session, ws: Workspace, actor_id: str, now: datetime) -> tuple[str, datetime]:
    for t in db.execute(select(EnrolmentToken).where(EnrolmentToken.workspace_id == ws.id,
                                                     EnrolmentToken.used_at.is_(None))).scalars():
        t.used_at = now  # an older unused token stops working when a new one is issued
    token = "agora-enrol-" + secrets.token_urlsafe(32)
    row = EnrolmentToken(workspace_id=ws.id, token_hash=_hash(token), created_by=actor_id, expires_at=now + TOKEN_TTL)
    db.add(row)
    db.flush()
    return token, row.expires_at


def request_enrolment(db: Session, group_id: str, actor_id: str, *, template: str, declaration: dict,
                      admin_keys: list[dict], encrypted_volume: bool = False, platform_fee: bool = False,
                      now: datetime | None = None, installs: dict | None = None,
                      agent_firewall: bool = False) -> dict:
    from . import people
    from .service import add_live, check_installs

    now = now or datetime.now(UTC)
    groups.require_group_admin(db, group_id, actor_id)
    if groups.get_group(db, group_id).status == "archived":
        raise Conflict("this group is archived")
    if template not in TEMPLATES:
        raise BadRequest("unknown template")
    if platform_fee and os.environ.get(FLAG_PLATFORM_FEE, "0") != "1":
        raise BadRequest("the platform fee is not enabled")
    decl = _clean_declaration(declaration)
    people.check_admin_keys(db, group_id, actor_id, admin_keys)
    sel = check_installs(installs)
    ws = Workspace(group_id=group_id, created_by=actor_id, provider="own_server", region="own", plan="own",
                   template=template, monthly_price_minor=0, state="enrolling", installs=sel or None,
                   access="mesh", agent_firewall=agent_firewall)
    add_live(db, ws)
    ws.hostname = f"ws-{ws.id[:12]}.{mesh_domain()}"
    db.add(OwnServer(workspace_id=ws.id, declaration=decl, encrypted_volume=encrypted_volume,
                     platform_fee_enabled=platform_fee))
    audit(db, ws, "enrolment_requested", actor_id, {"template": template, "encrypted_volume": encrypted_volume,
                                                    "attested_environment_declared": decl["attested_environment"]},
          None, "enrolling")
    for k in admin_keys:
        people.store_key(db, ws, k["user_id"], k.get("public_key", ""))
    meshmod.get_mesh_provider().ensure_group(group_id)
    token, exp = _issue_token(db, ws, actor_id, now)
    return {"workspace": ws, "token": token, "expires_at": exp}


def install_script(db: Session, ws: Workspace, token: str, agora_url: str) -> str:
    from .ownscript import render_install_script
    from .provision import recipients

    o = get_own(db, ws)
    return render_install_script(
        workspace_id=ws.id, template=ws.template, hostname=ws.hostname, node_name=f"ws-{ws.id[:12]}",
        recipients=recipients(db, ws), upload_rules=list(ws.upload_rules or []),
        encrypted_volume=o.encrypted_volume, data_volume_gb=20, agora_url=agora_url,
        login_server=login_server(), token=token, installs=ws.installs or None,
        agent_firewall="on" if ws.agent_firewall else None)


def reissue_token(db: Session, ws: Workspace, actor_id: str, now: datetime | None = None) -> tuple[str, datetime]:
    """A new install script while nothing has reported in yet: the first one was lost, expired, or its machine stopped
    half way. A machine that enrolled but never sent a heartbeat is forgotten (its network key stops working)."""
    from .provision import recipients

    groups.require_group_admin(db, ws.group_id, actor_id)
    states.lock(db, ws)
    if ws.provider != "own_server" or ws.state != "enrolling":
        raise Conflict("only a workspace that is still enrolling can get a new token")
    o = get_own(db, ws)
    if not recipients(db, ws):
        raise Conflict("register an admin key first")
    if o.machine_public_key:
        if not devices.revoke_all(db, ws):
            raise meshmod.MeshError("the half-enrolled machine could not be cut off")
        o.machine_public_key, o.fingerprint, o.enrolled_at = None, "", None
    token, exp = _issue_token(db, ws, actor_id, now or datetime.now(UTC))
    audit(db, ws, "enrolment_token_reissued", actor_id)
    return token, exp


def complete_enrolment(db: Session, workspace_id: str, token: str, machine_public_key: str, proof: str,
                       now: datetime | None = None) -> dict:
    """Called by the install script. One generic error for every failure, so tokens cannot be probed."""
    now = now or datetime.now(UTC)
    bad = Forbidden("invalid or expired enrolment token")
    row = db.execute(select(EnrolmentToken).where(EnrolmentToken.token_hash == _hash(token))).scalar_one_or_none()
    ws = db.get(Workspace, workspace_id)
    if row is not None and ws is not None:
        states.lock(db, ws)  # two machines with the same token: the second one waits and is refused
        db.refresh(row)
    if (row is None or ws is None or row.workspace_id != ws.id or ws.provider != "own_server"
            or ws.state != "enrolling" or row.used_at is not None or _aware(row.expires_at) <= now):
        raise bad
    own = get_own(db, ws)
    _, key_b64 = parse_machine_key(machine_public_key)
    if own.machine_public_key or not _verify(key_b64, proof, enrol_message(ws.id, row.token_hash)):
        raise bad
    row.used_at = now  # single use: consumed before anything else can fail
    own.machine_public_key = key_b64
    own.fingerprint = hashlib.sha256(base64.b64decode(key_b64)).hexdigest()[:32]
    own.enrolled_at, own.last_seq = now, 0
    provider = meshmod.get_mesh_provider()
    provider.ensure_group(ws.group_id)
    key = provider.create_key(ws.group_id, "server", timedelta(minutes=30))
    db.add(MeshDevice(workspace_id=ws.id, group_id=ws.group_id, user_id=None, kind="server", label="server",
                      node_name=f"ws-{ws.id[:12]}", key_id=key.id, key_expires_at=key.expires_at, state="pending"))
    audit(db, ws, "machine_enrolled", None, {"fingerprint": own.fingerprint})
    db.flush()
    return {"workspace_id": ws.id, "hostname": ws.hostname, "node_name": f"ws-{ws.id[:12]}",
            "mesh": {"login_server": login_server(), "auth_key": key.key, "expires_at": key.expires_at.isoformat()},
            "heartbeat_interval_seconds": HEARTBEAT_INTERVAL}


def heartbeat(db: Session, workspace_id: str, seq: int, ts: int, signature: str, body: bytes,
              now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    bad = Forbidden("heartbeat rejected")
    ws = db.get(Workspace, workspace_id)
    if ws is None or not 0 < seq <= MAX_SEQ or not 0 < ts < 2**40 or ws.provider != "own_server" or ws.state not in ("enrolling", "active", "unreachable"):
        raise bad
    own = get_own(db, ws)
    if not own.machine_public_key or not _verify(own.machine_public_key, signature,
                                                 heartbeat_message(ws.id, seq, ts, body)):
        raise bad
    states.lock(db, ws)
    db.refresh(own)
    if ws.state not in ("enrolling", "active", "unreachable") or not own.machine_public_key:
        raise bad  # detached meanwhile
    if abs(now - datetime.fromtimestamp(ts, UTC)) > CLOCK_SKEW or seq <= own.last_seq:
        raise bad  # stale or replayed
    try:
        report = json.loads(body or b"{}")
    except (ValueError, RecursionError) as exc:
        raise BadRequest("heartbeat body must be JSON") from exc
    own.last_seq, own.last_heartbeat_at = seq, now
    own.last_report = _clean_report(report if isinstance(report, dict) else {})
    if ws.state == "enrolling":
        for d in db.scalars(select(MeshDevice).where(MeshDevice.workspace_id == ws.id, MeshDevice.kind == "server",
                                                     MeshDevice.state == "pending")):
            d.state = "active"
        transition(db, ws, "active", "first_heartbeat")
        states.notify_admins(db, ws, "workspaces.ready", "Your own server is connected",
                             "It reported in for the first time. Open the workspace page for the next steps.")
        _post_ready(db, ws)
    elif ws.state == "unreachable":
        transition(db, ws, "active", "heartbeat_resumed")
    db.flush()
    return {"ok": True, "state": ws.state, "interval_seconds": HEARTBEAT_INTERVAL}


def _clean_report(r: dict) -> dict:
    """Keep only a small whitelist of operational facts. Never file names, users or content."""
    out: dict = {}
    for k in ("agent_version", "mesh_ip"):
        if isinstance(r.get(k), str):
            out[k] = r[k][:64]
    for k in ("disk_free_gb", "uptime_seconds", "cpu_seconds", "storage_gb"):
        if isinstance(r.get(k), (int, float)) and not isinstance(r.get(k), bool) \
                and abs(r[k]) < 1e15 and math.isfinite(r[k]):
            out[k] = r[k]
    if isinstance(r.get("services"), dict):
        out["services"] = {str(k)[:32]: bool(v) for k, v in list(r["services"].items())[:20]}
    return out


def _post_ready(db: Session, ws: Workspace) -> None:
    try:
        groups.post_to_group(db, ws.group_id, "Your group's own server joined the private mesh and is ready "
                             f"(http://{ws.hostname} from a device on the mesh). Agora cannot read it.",
                             topic="workspace")
    except Exception:
        log.exception("could not post own-server ready notice")


def tick_one(db: Session, ws: Workspace, now: datetime) -> None:
    own = get_own(db, ws)
    if ws.state == "enrolling":
        tokens = db.execute(select(EnrolmentToken).where(EnrolmentToken.workspace_id == ws.id)).scalars().all()
        live = [t for t in tokens if t.used_at is None and _aware(t.expires_at) > now]
        used = [t for t in tokens if own.machine_public_key and t.used_at is not None]
        stuck = own.machine_public_key and own.enrolled_at and now - _aware(own.enrolled_at) > ENROL_GRACE
        if (not own.machine_public_key and not live) or stuck:
            detach(db, ws, None, "enrolment_expired" if not used else "enrolment_incomplete")
            states.notify_admins(db, ws, "workspaces.enrol_expired", "Your own server was not connected in time",
                                 "The install script was not finished within the hour. Nothing on the machine was "
                                 "deleted. You can start again from the workspaces page.")
        return
    if ws.state == "active":
        last = _aware(own.last_heartbeat_at) or _aware(own.enrolled_at) or now
        if now - last > timedelta(seconds=HEARTBEAT_INTERVAL * MISSED_BEFORE_UNREACHABLE):
            transition(db, ws, "unreachable", "heartbeats_missed", details={"last_heartbeat": last.isoformat()})
            states.notify_admins(db, ws, "workspaces.unreachable", "Your own server stopped reporting",
                                 "It has not reported in for a while. Check the machine and its agora-heartbeat "
                                 "service. Your data is untouched.")


def detach(db: Session, ws: Workspace, actor_id: str | None, via: str) -> None:
    """Remove the machine from Agora and the mesh. NEVER touches data on the machine."""
    if ws.provider != "own_server" or ws.state == "detached":
        return
    states.lock(db, ws)
    if ws.state == "detached":
        return
    own = get_own(db, ws)
    ok = devices.revoke_all(db, ws)  # the machine and every member's device; the tick retries what did not work
    own.machine_public_key = None  # heartbeats stop verifying
    own.detached_at = datetime.now(UTC)
    transition(db, ws, "detached", "detached", actor_id,
               {"via": via, "mesh_cleanup_failed": not ok, "data_untouched": True})
    try:
        groups.post_to_group(db, ws.group_id, "The group's own server was detached from Agora. Nothing on the "
                             "machine was changed or deleted.", topic="workspace")
    except Exception:
        log.exception("could not post detach notice")


# ---- network policy and what members see ------------------------------------------------------------------------

def sync_policy(db: Session) -> dict:
    """Regenerate and push the whole tailnet policy from the groups that have a live workspace on the network."""
    ids = db.scalars(select(Workspace.group_id).where(
        Workspace.state.in_([s for s in LIVE_STATES if s not in ("failed", "paused", "ending")]),
        Workspace.access != "public").distinct())
    policy = meshmod.build_acl(sorted(ids))
    meshmod.get_mesh_provider().set_policy(policy)
    return policy


def public_view(db: Session, ws: Workspace) -> dict:
    o = get_own(db, ws)
    return {"declaration": o.declaration, "encrypted_volume": o.encrypted_volume, "fingerprint": o.fingerprint,
            "last_heartbeat_at": o.last_heartbeat_at.isoformat() if o.last_heartbeat_at else None,
            "report": o.last_report, "platform_fee_enabled": o.platform_fee_enabled, "billing": "none",
            "agora_verifies_nothing": DECLARATION_NOTICE}

