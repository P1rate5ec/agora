"""Routes: owner management under /v1/byoagent, MCP at POST /v1/byoagent/mcp, A2A under /v1/byoagent/a2a."""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from agora.core.auth import Principal, require_member_human
from agora.core.db import get_db, session_factory
from agora.core.errors import NotFound
from agora.fieldlimits import ITEMS, NAME, Text

from . import (
    a2a,
    a2a_shapes,
    activity,
    approvals,
    grants,
    group_access,
    mcp,
    oauth_urls,
    posting,
    protocol,
    service,
)
from .models import ByoAgent, ByoToken
from .service import AgentPrincipal

router = APIRouter(prefix="/byoagent", tags=["byoagent"])
log = logging.getLogger("agora.byoagent")


def _tripwire(token: str, request: Request | None) -> None:
    """A rejected agent token might be a honeytoken (decoy agt_ credential). Mirrors core.auth._tripwire: only on the
    rejection path, no DB work unless the token is decoy-shaped, own session so the hit survives the 401's rollback."""
    try:
        from agora.modules.tripwire import api as tw
    except ImportError:
        return
    if not token or not tw.looks_like_decoy(token):
        return
    ctx: dict = {}
    if request is not None:
        ctx = {"ip": request.client.host if request.client else None, "path": request.url.path,
               "user_agent": request.headers.get("user-agent", "")}
    s = session_factory()()
    try:
        tw.check_presented_token(s, token, ctx)
        s.commit()
    except Exception:  # the 401 must still be returned
        s.rollback()
        log.exception("tripwire check failed")
    finally:
        s.close()


def get_agent_principal(request: Request, authorization: str | None = Header(default=None),
                        db: Session = Depends(get_db)) -> AgentPrincipal:
    """Authenticate `Authorization: Bearer agt_...`. Human and dev tokens are refused here."""
    token = authorization.split(" ", 1)[1].strip() if authorization and authorization.lower().startswith("bearer ") else ""
    p = service.authenticate(db, token)
    if p is None:
        # The 401 below rolls this request back anyway; release its pooled connection NOW so the tripwire's own session
        # never waits for a second connection while this one is held (pool self-deadlock under concurrent bad tokens).
        db.rollback()
        _tripwire(token, request)
        # resource_metadata lets MCP clients (Claude, ChatGPT, IDEs) find Agora's sign-in and connect with one URL.
        challenge = oauth_urls.challenge(service.DEFAULT_SCOPES, "invalid_token" if token else "")
        raise HTTPException(status_code=401, detail="invalid agent token", headers={"WWW-Authenticate": challenge})
    grants.require_switch_off(db, "agents")  # operator kill switch: refuse every BYO agent call
    db.commit()  # saves "last used" and gives the connection back: the message body may still be on its way, slowly
    return p


class AgentIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=1000)


class TokenIn(BaseModel):
    scopes: list[Text] = Field(max_length=ITEMS)
    expires_in_days: int = 90
    label: str = Field("", max_length=NAME)


def _agent_out(a: ByoAgent) -> dict[str, Any]:
    return {"id": a.id, "user_id": a.user_id, "name": a.name, "description": a.description, "status": a.status,
            "is_ai": True, "created_at": a.created_at, "revoked_at": a.revoked_at, "last_used_at": a.last_used_at,
            "after_reading": posting.mode(a)}


def _token_out(t: ByoToken) -> dict[str, Any]:
    return {"id": t.id, "agent_id": t.agent_id, "prefix": t.prefix, "label": t.label, "scopes": t.scopes, "expires_at": t.expires_at,
            "revoked_at": t.revoked_at, "last_used_at": t.last_used_at, "created_at": t.created_at}


@router.get("/scopes")
def scopes() -> dict:
    return {"scopes": list(service.SCOPES), "items": [service.scope_info(s) for s in service.SCOPES]}


@router.post("/agents", status_code=201)
def create_agent(body: AgentIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    from agora.modules.moderation.api import check_name

    return service.saved(db, _agent_out(service.create_agent(db, p.user_id, check_name(body.name), body.description)))


@router.get("/agents")
def list_agents(p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.execute(select(ByoAgent).where(ByoAgent.owner_id == p.user_id).order_by(ByoAgent.created_at.desc())).scalars()
    return [_agent_out(a) for a in rows]


@router.delete("/agents/{agent_id}")
def revoke_agent(agent_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return service.saved(db, _agent_out(service.revoke_agent(db, p.user_id, agent_id)))


class PostingIn(BaseModel):
    after_reading: Literal["ask", "direct"]
    understood: bool = False  # the owner read posting.DIRECT_WARNING


@router.get("/posting-warning")
def posting_warning(p: Principal = Depends(require_member_human)) -> dict:
    return {"text": posting.DIRECT_WARNING}


@router.put("/agents/{agent_id}/posting")
def set_posting(agent_id: str, body: PostingIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    """What happens when this AI wants to post within an hour of reading text by other members: I approve it, or it goes out."""
    return service.saved(db, _agent_out(posting.set_mode(db, p.user_id, agent_id, body.after_reading, body.understood)))


@router.post("/agents/{agent_id}/tokens", status_code=201)
def create_token(agent_id: str, body: TokenIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    agent = service.get_owned(db, p.user_id, agent_id)
    tok, secret = service.issue_token(db, agent, body.scopes, body.expires_in_days, body.label)
    return service.saved(db, {**_token_out(tok), "token": secret, "shown_once": True})


@router.get("/agents/{agent_id}/tokens")
def list_tokens(agent_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> list[dict]:
    service.get_owned(db, p.user_id, agent_id)
    return [_token_out(t) for t in db.execute(select(ByoToken).where(ByoToken.agent_id == agent_id).order_by(ByoToken.created_at.desc())).scalars()]


@router.delete("/tokens/{token_id}")
def revoke_token(token_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return service.saved(db, _token_out(service.revoke_token(db, p.user_id, token_id)))


@router.get("/audit")
def audit_log(agent_id: str | None = None, limit: int = 100, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> list[dict]:
    return activity.listing(db, p.user_id, agent_id, limit)


@router.get("/approvals")
def list_approvals(status: Literal["pending", "approved", "rejected"] = "pending", p: Principal = Depends(require_member_human),
                   db: Session = Depends(get_db)) -> list[dict]:
    """Drafts my outside AIs wrote for me, newest first, in words I can review."""
    return approvals.listing(db, p.user_id, status)


class ApproveDraftIn(BaseModel):
    text: str | None = Field(default=None, max_length=10_000)  # the owner's edited version


@router.post("/approvals/{approval_id}/{decision}")
def decide(approval_id: str, decision: Literal["approve", "reject"], body: ApproveDraftIn | None = None, p: Principal = Depends(require_member_human),
           db: Session = Depends(get_db)) -> dict:
    """Third-pass audit N5: the owner must have passed the age check. Spending money needs an adult (18+), as on the agents
    route: both lists show the same drafts."""
    from agora.modules.agents.approvals import require_adult_to_spend

    if decision == "approve":
        require_adult_to_spend(db, p, approval_id)
    return service.saved(db, approvals.decide(db, p.user_id, approval_id, decision == "approve", body.text if body else None))


@router.get("/handshakes")
def handshakes(p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> list[dict]:
    return a2a.handshakes(db, p.user_id)


# ---------------------------------------------------------------- group access

class GroupGrantIn(BaseModel):
    group_id: str = Field(min_length=1, max_length=64)
    scopes: list[Text] = Field(default_factory=lambda: ['read'], max_length=ITEMS)


@router.post("/agents/{agent_id}/group-grants", status_code=201)
def create_group_grant(agent_id: str, body: GroupGrantIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    """The owner lets ONE of their agents use ONE group they belong to. An agent can never grant itself."""
    return service.saved(db, grants.grant_out(db, grants.create_grant(db, p.user_id, agent_id, body.group_id, body.scopes)))


@router.get("/agents/{agent_id}/group-grants")
def list_group_grants(agent_id: str, include_revoked: bool = False, p: Principal = Depends(require_member_human),
                      db: Session = Depends(get_db)) -> list[dict]:
    return [grants.grant_out(db, g) for g in grants.list_for_agent(db, p.user_id, agent_id, include_revoked)]


@router.get("/agents/{agent_id}/groups")
def agent_groups(agent_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    """Every group I am in, what its AI setting allows, and what this agent may do there."""
    return group_access.listing(db, p.user_id, agent_id)


class GroupAccessIn(BaseModel):
    group_id: str = Field(min_length=1, max_length=64)
    scopes: list[Text] = Field(default_factory=list, max_length=ITEMS)


class GroupsIn(BaseModel):
    groups: list[GroupAccessIn] = Field(max_length=500)


@router.put("/agents/{agent_id}/groups")
def set_agent_groups(agent_id: str, body: GroupsIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    """Replace the whole list: a group left out is removed. All of it is saved or none of it."""
    return service.saved(db, group_access.replace(db, p.user_id, agent_id, [(g.group_id, g.scopes) for g in body.groups]))


@router.delete("/group-grants/{grant_id}")
def revoke_group_grant(grant_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return service.saved(db, grants.grant_out(db, grants.owner_revoke(db, p.user_id, grant_id)))


@router.get("/groups/{group_id}/agent-grants")
def group_agent_grants(group_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> list[dict]:
    """Group admins: every outside AI agent currently allowed into this group."""
    return grants.list_for_group(db, p.user_id, group_id)


@router.delete("/groups/{group_id}/agent-grants/{grant_id}")
def admin_revoke_grant(group_id: str, grant_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return service.saved(db, grants.grant_out(db, grants.admin_revoke(db, p.user_id, group_id, grant_id)))


# ---------------------------------------------------------------- MCP and A2A (agent-authenticated)

MAX_BODY = 256 * 1024


_BROKEN = re.compile("[\x00\ud800-\udfff]")


def _storable(value: Any) -> Any:
    """Without the characters no database column and no answer can hold: NUL and half surrogate pairs."""
    if isinstance(value, str):
        return _BROKEN.sub("", value)
    if isinstance(value, list):
        return [_storable(v) for v in value]
    return {_BROKEN.sub("", k): _storable(v) for k, v in value.items()} if isinstance(value, dict) else value


async def _json(request: Request) -> Any:
    """The parsed body, or ValueError. Reads at most MAX_BODY."""
    raw = b""
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > MAX_BODY:
            raise HTTPException(status_code=413, detail="message too large")
    try:
        return _storable(json.loads(raw))
    except RecursionError as exc:
        raise ValueError("nested too deeply") from exc


def _check_origin(request: Request) -> None:
    if not protocol.origin_allowed(request.headers.get("origin")):
        raise HTTPException(status_code=403, detail="origin not allowed")


@router.post("/mcp", dependencies=[Depends(_check_origin)])
async def mcp_endpoint(request: Request, p: AgentPrincipal = Depends(get_agent_principal), db: Session = Depends(get_db)) -> Response:
    try:
        body = await _json(request)
    except ValueError:
        reply = protocol.error(None, protocol.PARSE_ERROR, "parse error", 400)
    else:
        reply = await run_in_threadpool(lambda: service.saved(db, mcp.handle(db, p, body, request.headers)))
    if reply.body is None:
        return Response(status_code=reply.status)
    return Response(protocol.dumps(reply.body), status_code=reply.status, headers=reply.headers, media_type="application/json")


@router.get("/mcp")
@router.delete("/mcp")
def mcp_other() -> Response:
    return Response(status_code=405, headers={"Allow": "POST"})  # no event stream and no session to end


@router.get("/a2a/{agent_id}/agent-card.json")
def agent_card(agent_id: str, request: Request, a2a_version: str | None = Header(default=None), db: Session = Depends(get_db)) -> dict:
    a = db.get(ByoAgent, agent_id)
    if a is None or a.status != "active":
        raise NotFound("agent not found")
    return a2a_shapes.agent_card(a, oauth_urls.base_url(), a2a_version)


def _a2a(db: Session, p: AgentPrincipal, agent_id: str, body: Any, version: str | None) -> dict:
    out = a2a.handle(db, p, agent_id, body, version)
    posting.note_read(db, p.agent_id)  # the answer carries what another member wrote about themselves
    return out


@router.post("/a2a/{agent_id}")
async def a2a_endpoint(agent_id: str, request: Request, p: AgentPrincipal = Depends(get_agent_principal), db: Session = Depends(get_db)) -> Response:
    version = request.headers.get("a2a-version") or request.query_params.get("A2A-Version")
    try:
        body = await _json(request)
    except ValueError:
        out = a2a_shapes.error(None, -32700, "parse error")
    else:
        out = await run_in_threadpool(lambda: service.saved(db, _a2a(db, p, agent_id, body, version)))
    return Response(protocol.dumps(out), media_type="application/json")


from .oauth_router import oauth_router  # after the routes above so both share the /byoagent prefix

router.include_router(oauth_router)
