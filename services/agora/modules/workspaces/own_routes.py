"""Routes for own-server enrolment, machine heartbeats and mesh devices (included by router.py).

The own-server routes are behind `AGORA_FLAG_OWN_SERVER=1` (OFF by default: needs legal review because groups may
declare regulated-data environments). Mesh device routes work for any workspace on the private network.
"""
from __future__ import annotations

import os

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_human
from agora.core.db import get_db
from agora.core.errors import Forbidden
from agora.fieldlimits import CODE, HASH, ID, ITEMS, LINE, NAME, TEXT
from agora.modules.staffaudit import api as staffaudit

from . import devices, ownserver, service
from .access import member_ws, outside_services, own_server_on
from .installs import InstallsIn

router = APIRouter()
OWN = [Depends(own_server_on)]


class Declaration(BaseModel):
    administrator: str = Field(description='Who administers the machine (a person, team or IT office)', max_length=TEXT)
    policy_reference: str = Field("", max_length=TEXT)
    attested_environment: bool = False
    attestation_note: str = Field("", max_length=LINE)


class AdminKeyIn(BaseModel):
    user_id: str = Field(max_length=ID)
    public_key: str = Field(max_length=HASH)


class EnrolIn(InstallsIn):
    template: str = Field("mix", max_length=CODE)
    declaration: Declaration
    admin_keys: list[AdminKeyIn] = Field(max_length=ITEMS)
    encrypted_volume: bool = False
    platform_fee: bool = False
    agent_firewall: bool = False


class EnrolProof(BaseModel):
    token: str = Field(max_length=HASH)
    machine_public_key: str = Field(max_length=HASH)
    proof: str = Field(max_length=HASH)


class DeviceIn(BaseModel):
    label: str = Field("device", max_length=NAME)


def _base_url(request: Request) -> str:
    return os.environ.get("AGORA_PUBLIC_URL") or str(request.base_url).rstrip("/")


@router.post("/groups/{group_id}/own-server", status_code=201, dependencies=OWN)
def request_enrolment(group_id: str, body: EnrolIn, request: Request, db: Session = Depends(get_db),
                      p: Principal = Depends(require_human)):
    with outside_services():
        r = ownserver.request_enrolment(db, group_id, p.user_id, template=body.template,
                                        declaration=body.declaration.model_dump(),
                                        admin_keys=[k.model_dump() for k in body.admin_keys],
                                        encrypted_volume=body.encrypted_volume, platform_fee=body.platform_fee,
                                        installs=body.selection(), agent_firewall=body.agent_firewall)
    ws = r["workspace"]
    script = ownserver.install_script(db, ws, r["token"], _base_url(request))
    return {"workspace": service.workspace_dict(db, ws), "expires_at": r["expires_at"].isoformat(),
            "install_script": script,
            "note": "Shown once. Read it, then run it as root on your own machine. The token inside works once and "
                    "expires in one hour. Agora stores only the machine's PUBLIC key and verifies nothing about "
                    "the machine or your declaration."}


@router.post("/{workspace_id}/own-server/token", dependencies=OWN)
def reissue(workspace_id: str, request: Request, db: Session = Depends(get_db), p: Principal = Depends(require_human)):
    ws = member_ws(db, workspace_id, p.user_id, admin=True)
    with outside_services():
        token, exp = ownserver.reissue_token(db, ws, p.user_id)
    return {"expires_at": exp.isoformat(), "install_script": ownserver.install_script(db, ws, token, _base_url(request))}


@router.post("/{workspace_id}/own-server/detach", dependencies=OWN)
def detach(workspace_id: str, db: Session = Depends(get_db), p: Principal = Depends(require_human)):
    ws = member_ws(db, workspace_id, p.user_id, admin=True)
    ownserver.detach(db, ws, p.user_id, "admin")
    return {"state": ws.state, "data_untouched": True,
            "note": "Nothing on your machine was changed. Run `sudo agora-detach` there to stop the helper services."}


@router.post("/own/{workspace_id}/enrol", dependencies=OWN)
def enrol(workspace_id: str, body: EnrolProof, db: Session = Depends(get_db)):
    """Called by the install script (no user session: the one-time token and the key proof are the credentials)."""
    with outside_services():
        return ownserver.complete_enrolment(db, workspace_id, body.token, body.machine_public_key, body.proof)


async def _small_body(request: Request) -> bytes:
    body = b""
    async for part in request.stream():  # stop reading at the limit: this route has no signed-in user
        body += part
        if len(body) > 8192:
            raise Forbidden("heartbeat rejected")
    return body


@router.post("/own/{workspace_id}/heartbeat", dependencies=OWN)
def heartbeat(workspace_id: str, body: bytes = Depends(_small_body), db: Session = Depends(get_db),
              x_agora_seq: int = Header(), x_agora_timestamp: int = Header(), x_agora_signature: str = Header()):
    return ownserver.heartbeat(db, workspace_id, x_agora_seq, x_agora_timestamp, x_agora_signature, body)


@router.post("/{workspace_id}/mesh/devices", status_code=201)
def request_device(workspace_id: str, body: DeviceIn, db: Session = Depends(get_db),
                   p: Principal = Depends(require_human)):
    ws = member_ws(db, workspace_id, p.user_id)
    with outside_services():
        return devices.request_device_key(db, ws, p.user_id, body.label)


@router.get("/{workspace_id}/mesh/devices")
def my_devices(workspace_id: str, db: Session = Depends(get_db), p: Principal = Depends(get_principal)):
    return devices.list_devices(db, member_ws(db, workspace_id, p.user_id), p.user_id)


@router.delete("/{workspace_id}/mesh/devices/{device_id}")
def remove_device(workspace_id: str, device_id: str, db: Session = Depends(get_db),
                  p: Principal = Depends(require_human)):
    state = devices.revoke_device(db, member_ws(db, workspace_id, p.user_id), device_id, p.user_id)
    return {"revoked": state == "revoked", "state": state}


@router.post("/mesh/policy/sync")
def sync_policy(db: Session = Depends(get_db), p: Principal = Depends(staffaudit.admin_human)):
    staffaudit.record(db, p, "workspaces.mesh_policy_sync", (), ("workspaces_mesh", None))
    with outside_services():
        return {"policy": ownserver.sync_policy(db)}
