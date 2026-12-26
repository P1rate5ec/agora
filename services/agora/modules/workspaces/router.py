"""HTTP routes for group workspaces. Membership is checked on every route (access.member_ws)."""
from __future__ import annotations

import os
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Header, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.auth import Principal, get_principal, require_human
from agora.core.config import get_settings
from agora.core.db import get_db
from agora.core.errors import BadRequest, Forbidden, NotFound
from agora.fieldlimits import CODE, HASH, ID, ITEMS, LINE, TEXT, Text
from agora.modules.staffaudit import api as staffaudit
from agora.modules.tripwire.api import exports_open

from . import costs, ending, exports, lifecycle, people, rules, service, states
from .access import AdultHuman, features, member_ws, outside_services, renting_on
from .installs import InstallsIn
from .models import OperatorTask, Workspace

router = APIRouter(prefix="/workspaces", tags=["workspaces"])
MOBILE_CLIENTS = {"ios", "android", "mobile"}


def default_provider() -> str:
    """Provider used when a client names none (the web form sends the catalog's): Vultr when it is switched on, the
    manual (operator-run) provider in production otherwise, and the in-memory fake in dev and tests."""
    s = get_settings()
    if s.workspaces_enable_real_provider.strip() == "1" and os.environ.get("AGORA_WORKSPACES_VULTR_API_KEY"):
        return "vultr"
    return "manual" if s.is_production else "fake"


class AdminKey(BaseModel):
    user_id: str = Field(max_length=ID)
    public_key: str = Field(description='X25519 public key: base64 of 32 bytes, or an age1... recipient', max_length=HASH)


class CreateIn(InstallsIn):
    region: str = Field(max_length=CODE)
    plan: str = Field(max_length=CODE)
    template: str = Field(max_length=CODE)
    admin_keys: list[AdminKey] = Field(max_length=ITEMS)
    upload_rules: list[Text] = Field(default=[], max_length=ITEMS)
    provider: str | None = Field(None, max_length=CODE)  # None: the server's default (default_provider())
    grace_days: int = 14
    billing_split: dict | None = None
    os: str = Field("linux", max_length=CODE, description="linux | windows (provider price + 20%)")
    agent_firewall: bool = True
    agent_firewall_reason: str = Field("", max_length=TEXT, description="needed to switch it off on a rented server")
    expected_price_minor: int | None = Field(None, description="the monthly price the person saw: 409 if it changed")


class KeyIn(BaseModel):
    public_key: str = Field(max_length=HASH)


class RulesIn(BaseModel):
    rules: list[Text] = Field(max_length=ITEMS)


class SplitIn(BaseModel):
    mode: str = Field(max_length=CODE)
    payer_id: str | None = Field(None, max_length=ID)
    shares: dict[str, int] | None = Field(None, max_length=2000)


class ShamirIn(BaseModel):
    k: int
    n: int


class ConfirmIn(BaseModel):
    confirm: str = Field(max_length=TEXT)


class FirewallIn(BaseModel):
    on: bool
    reason: str = Field("", max_length=TEXT)


class StaffEndIn(BaseModel):
    reason: str = Field(max_length=LINE)


class TaskDoneIn(BaseModel):
    status: str = Field("running", max_length=CODE)
    main_ip: str | None = Field(None, max_length=TEXT)
    instance_ref: str | None = Field(None, max_length=TEXT)
    sealed_credentials: str | None = Field(None, max_length=TEXT, description="Windows: the first sign-in, "
                                           "age-encrypted (armored) to the task's `recipients`")


@router.get("/catalog")
def get_catalog(provider: str | None = None, installs: bool = False, db: Session = Depends(get_db),
                p: Principal = Depends(get_principal)):
    """`installs=true` adds the tool-bundle catalogue (fields, bundles, their tools; ~100 KB) for the create form."""
    if provider not in ("fake", "vultr", "manual") or (provider == "fake" and get_settings().is_production):
        provider = default_provider()
    with outside_services():
        return service.catalog(db, provider, with_installs=installs) | {"features": features()}


@router.get("/installs/catalog.json", include_in_schema=True)
def installs_catalog_file():
    """agora-install's catalogue, byte for byte. Public (no secrets in it): a new workspace downloads it at first
    boot and checks it against the SHA-256 pinned in its user-data."""
    from . import installs

    if not installs.available():
        raise NotFound("catalogue not available")
    return Response(installs.catalog_bytes(), media_type="application/json",
                    headers={"X-Catalog-SHA256": installs.catalog_sha256(), "Cache-Control": "public, max-age=300"})


@router.get("/mine")
def my_workspaces(db: Session = Depends(get_db), p: Principal = Depends(get_principal)):
    """The caller's groups, each with its live workspace or null."""
    return {"groups": service.mine(db, p.user_id), "features": features(), "purchase": service.PURCHASE}


@router.post("/groups/{group_id}", status_code=201)
def create(group_id: str, body: CreateIn, p: AdultHuman, db: Session = Depends(get_db),
           x_agora_client: str | None = Header(default=None)):
    if (x_agora_client or "").lower() in MOBILE_CLIENTS:
        raise Forbidden("workspaces are bought on the web; the mobile app is for using them")
    if not renting_on():
        raise Forbidden("renting a server is not open yet: payments are switched off on this Agora server")
    body.provider = body.provider or default_provider()
    if body.provider not in ("fake", "vultr", "manual"):
        raise Forbidden("unknown provider")
    if body.provider == "fake" and get_settings().is_production:
        raise Forbidden("the fake server provider is for dev and tests only; use vultr or manual")
    with outside_services():
        ws = service.create_workspace(
            db, group_id, p.user_id, region=body.region, plan=body.plan, template=body.template,
            admin_keys=[k.model_dump() for k in body.admin_keys], upload_rules=body.upload_rules,
            provider=body.provider, grace_days=body.grace_days, billing_split=body.billing_split,
            installs=body.selection(), os_kind=body.os, agent_firewall=body.agent_firewall,
            agent_firewall_reason=body.agent_firewall_reason, expected_price_minor=body.expected_price_minor)
    return service.workspace_dict(db, ws)


@router.get("/groups/{group_id}")
def for_group(group_id: str, db: Session = Depends(get_db), p: Principal = Depends(get_principal)):
    groups.require_member(db, group_id, p.user_id)
    ws = service.live_workspace_for_group(db, group_id)
    return {"workspace": service.workspace_dict(db, ws) if ws else None, "purchase": service.PURCHASE}


@router.get("/{workspace_id}")
def get_one(workspace_id: str, db: Session = Depends(get_db), p: Principal = Depends(get_principal)):
    return service.workspace_dict(db, member_ws(db, workspace_id, p.user_id))


@router.get("/{workspace_id}/events")
def audit_trail(workspace_id: str, limit: int = Query(200, ge=1, le=500),
                before: str | None = Query(None, max_length=ID), db: Session = Depends(get_db),
                p: Principal = Depends(get_principal)):
    """The newest `limit` entries, oldest first. `before`: an entry id, for older ones."""
    rows = service.events_for(db, member_ws(db, workspace_id, p.user_id), limit, before)
    return {"events": rows, "more": len(rows) == limit}


# ---- keys, rules, the agent firewall ----------------------------------------------------------------------------------

@router.put("/{workspace_id}/keys/me")
def register_my_key(workspace_id: str, body: KeyIn, db: Session = Depends(get_db),
                    p: Principal = Depends(require_human)):
    ws = member_ws(db, workspace_id, p.user_id, admin=True, live=True)
    row = people.register_key(db, ws, p.user_id, body.public_key)
    return {"fingerprint": row.fingerprint, "keys_changed_at": ws.keys_changed_at and ws.keys_changed_at.isoformat(),
            "note": "Keys added after setup do not open the recovery bundle yet: an admin runs `sudo agora-rekey` on "
                    "the server with the list of current keys (GET keys/recipients)."}


@router.get("/{workspace_id}/keys/recipients")
def key_recipients(workspace_id: str, db: Session = Depends(get_db), p: Principal = Depends(require_human)):
    return people.recipients_file(db, member_ws(db, workspace_id, p.user_id, admin=True))


@router.post("/{workspace_id}/keys/applied")
def keys_applied(workspace_id: str, db: Session = Depends(get_db), p: Principal = Depends(require_human)):
    """An admin made the new recovery bundle on the server."""
    people.keys_applied(db, member_ws(db, workspace_id, p.user_id, admin=True, live=True), p.user_id)
    return {"keys_changed_at": None}


@router.delete("/{workspace_id}/keys/{user_id}")
def remove_key(workspace_id: str, user_id: str, db: Session = Depends(get_db), p: Principal = Depends(require_human)):
    ws = member_ws(db, workspace_id, p.user_id, live=True)
    people.remove_key(db, ws, p.user_id if user_id == "me" else user_id, p.user_id)
    return {"removed": True}


@router.put("/{workspace_id}/upload-rules")
def change_rules(workspace_id: str, body: RulesIn, db: Session = Depends(get_db),
                 p: Principal = Depends(require_human)):
    return rules.change_rules(db, member_ws(db, workspace_id, p.user_id), p.user_id, body.rules)


@router.get("/{workspace_id}/upload-rules/config")
def rules_config(workspace_id: str, db: Session = Depends(get_db), p: Principal = Depends(get_principal)):
    return rules.rules_config_for(member_ws(db, workspace_id, p.user_id))


@router.put("/{workspace_id}/agent-firewall")
def set_agent_firewall(workspace_id: str, body: FirewallIn, db: Session = Depends(get_db),
                       p: Principal = Depends(require_human)):
    ws = member_ws(db, workspace_id, p.user_id, admin=True, live=True)
    return rules.set_firewall(db, ws, p.user_id, body.on, body.reason)


# ---- money ----------------------------------------------------------------------------------------------------------

@router.put("/{workspace_id}/billing-split")
def set_split(workspace_id: str, body: SplitIn, db: Session = Depends(get_db), p: Principal = Depends(require_human)):
    ws = member_ws(db, workspace_id, p.user_id, live=True)
    return costs.set_split(db, ws, p.user_id, body.model_dump(exclude_none=True))


@router.get("/{workspace_id}/shares")
def shares(workspace_id: str, db: Session = Depends(get_db), p: Principal = Depends(get_principal)):
    return costs.costs_view(db, member_ws(db, workspace_id, p.user_id))


@router.put("/{workspace_id}/shamir")
def set_shamir(workspace_id: str, body: ShamirIn, db: Session = Depends(get_db), p: Principal = Depends(require_human)):
    ws = member_ws(db, workspace_id, p.user_id, live=True)
    return {"policy": service.set_shamir_policy(db, ws, p.user_id, body.k, body.n),
            "note": "Split the recovery secret on your own devices; Agora never sees the secret or the shares."}


# ---- a copy of your own files -------------------------------------------------------------------------------------------

@router.post("/{workspace_id}/export", status_code=202, dependencies=[Depends(exports_open)])
def export(workspace_id: str, db: Session = Depends(get_db), p: Principal = Depends(require_human)):
    req = exports.request_export(db, member_ws(db, workspace_id, p.user_id), p.user_id)
    return {"export_request_id": req.id, "status": req.status}


@router.get("/{workspace_id}/exports")
def export_requests(workspace_id: str, db: Session = Depends(get_db), p: Principal = Depends(require_human)):
    return {"requests": exports.list_for(db, member_ws(db, workspace_id, p.user_id), p.user_id)}


@router.post("/{workspace_id}/exports/{request_id}/done")
def export_done(workspace_id: str, request_id: str, db: Session = Depends(get_db),
                p: Principal = Depends(require_human)):
    return exports.finish(db, member_ws(db, workspace_id, p.user_id, admin=True), request_id, p.user_id)


@router.post("/{workspace_id}/exports/{request_id}/cancel")
def export_cancel(workspace_id: str, request_id: str, db: Session = Depends(get_db),
                  p: Principal = Depends(require_human)):
    return exports.cancel(db, member_ws(db, workspace_id, p.user_id), request_id, p.user_id)


# ---- running, retrying, ending --------------------------------------------------------------------------------------------

@router.get("/{workspace_id}/windows-sign-in")
def windows_sign_in(workspace_id: str, db: Session = Depends(get_db), p: Principal = Depends(require_human)):
    return service.windows_sign_in(db, member_ws(db, workspace_id, p.user_id, admin=True))


@router.post("/{workspace_id}/resume")
def resume(workspace_id: str, p: AdultHuman, db: Session = Depends(get_db)):
    ws = member_ws(db, workspace_id, p.user_id, admin=True)
    with outside_services():
        ok = lifecycle.resume(db, ws, datetime.now(UTC), p.user_id)
    return {"resumed": ok, "state": ws.state}


@router.post("/{workspace_id}/retry")
def retry(workspace_id: str, p: AdultHuman, db: Session = Depends(get_db)):
    """After `failed`: try again (the already-paid period is reused, not charged twice)."""
    ws = member_ws(db, workspace_id, p.user_id, admin=True)
    states.lock(db, ws)
    lifecycle.transition(db, ws, "awaiting_funds", "retry", p.user_id)
    lifecycle.try_fund_and_start(db, ws, datetime.now(UTC))
    return service.workspace_dict(db, ws)


@router.post("/{workspace_id}/end")
def end(workspace_id: str, db: Session = Depends(get_db), p: Principal = Depends(require_human)):
    return ending.request_end(db, member_ws(db, workspace_id, p.user_id, admin=True), p.user_id)


@router.post("/{workspace_id}/end/cancel")
def end_cancel(workspace_id: str, db: Session = Depends(get_db), p: Principal = Depends(require_human)):
    ws = member_ws(db, workspace_id, p.user_id, admin=True)
    ending.cancel_end(db, ws, p.user_id)
    return {"end_requested": False, "state": ws.state}


@router.post("/{workspace_id}/end/confirm")
def end_confirm(workspace_id: str, body: ConfirmIn, db: Session = Depends(get_db),
                p: Principal = Depends(require_human)):
    ws = member_ws(db, workspace_id, p.user_id, admin=True)
    ending.confirm_end(db, ws, p.user_id, body.confirm)
    return {"state": ws.state}


# ---- staff ---------------------------------------------------------------------------------------------

@router.get("/admin/operator-tasks")
def operator_tasks(db: Session = Depends(get_db), p: Principal = Depends(staffaudit.admin_human)):
    rows = db.scalars(select(OperatorTask).where(OperatorTask.status == "pending")
                      .order_by(OperatorTask.created_at, OperatorTask.id).limit(200)).all()
    return staffaudit.audited(db, p, "workspaces.operator_tasks_view", {"tasks": [
        {"id": t.id, "workspace_id": t.workspace_id, "action": t.action, "details": t.details} for t in rows]},
        ("operator_tasks", None))


@router.post("/admin/operator-tasks/{task_id}/complete")
def complete_task(task_id: str, body: TaskDoneIn, db: Session = Depends(get_db),
                  p: Principal = Depends(staffaudit.admin_human)):
    t = service.complete_task(db, task_id, p.user_id, body.model_dump(exclude_none=True))
    staffaudit.record(db, p, "workspaces.operator_task_complete", [], ("operator_task", task_id))
    return {"id": t.id, "status": t.status}


@router.get("/admin/attention")
def attention(db: Session = Depends(get_db), p: Principal = Depends(staffaudit.admin_human)):
    """Workspaces that may need a person at Agora: stuck renting or ending, failed, or nobody left in the group.
    Ids and states only."""
    return staffaudit.audited(db, p, "workspaces.attention_view",
                              {"workspaces": ending.needs_attention(db, datetime.now(UTC))}, ("workspaces", None))


@router.post("/admin/workspaces/{workspace_id}/end")
def staff_end(workspace_id: str, body: StaffEndIn, db: Session = Depends(get_db),
              p: Principal = Depends(staffaudit.admin_human)):
    """Only for a workspace whose group has no members left."""
    ws = db.get(Workspace, workspace_id)
    if ws is None:
        raise NotFound("workspace not found")
    if not body.reason.strip():
        raise BadRequest("say why")
    ending.staff_end(db, ws, body.reason)
    staffaudit.record(db, p, "workspaces.staff_end", [], ("workspace", workspace_id), body.reason)
    return {"state": ws.state}


@router.post("/admin/tick")
def run_tick(db: Session = Depends(get_db), p: Principal = Depends(staffaudit.admin_human)):
    staffaudit.record(db, p, "workspaces.tick", (), ("workspaces", None))
    return {"processed": lifecycle.tick(db)}


from .own_routes import router as _own_router

router.include_router(_own_router)

from .fair_routes import router as _fair_router

router.include_router(_fair_router)

from .storage_routes import router as _storage_router

router.include_router(_storage_router)
