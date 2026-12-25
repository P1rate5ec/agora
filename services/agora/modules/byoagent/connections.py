"""A member's connected AI apps: what each may do, which groups it may use, and changing that without reconnecting."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, NotFound
from agora.core.ids import utcnow
from agora.core.models import Group

from . import posting, service
from .models import AgentGroupGrant, ByoAgent, ByoToken, OAuthClient, OAuthGrant, OAuthRefresh
from .oauth_clients import display_name


def of_owner(db: Session, owner_id: str) -> list[dict[str, Any]]:
    rows = db.execute(select(OAuthGrant, ByoAgent, OAuthClient).join(ByoAgent, ByoAgent.id == OAuthGrant.agent_id)
                      .outerjoin(OAuthClient, OAuthClient.client_id == OAuthGrant.client_id)
                      .where(OAuthGrant.owner_id == owner_id, OAuthGrant.revoked_at.is_(None), ByoAgent.status == "active")
                      .order_by(OAuthGrant.created_at.desc())).all()
    groups = _groups(db, [a.id for _, a, _ in rows])
    drafts = _pending(db, owner_id)
    return [_out(g, a, c, groups.get(a.id, []), drafts.get(a.id, 0)) for g, a, c in rows]


def _out(g: OAuthGrant, a: ByoAgent, c: OAuthClient | None, groups: list[dict[str, Any]], drafts: int) -> dict[str, Any]:
    return {"grant_id": g.id, "agent_id": a.id, "app": display_name(c) if c else a.name, "verified": bool(c and c.kind == "cimd"),
            "scopes": g.scopes, "permissions": [service.scope_info(s) for s in service.SCOPES if s in (g.scopes or [])],
            "groups": groups, "after_reading": posting.mode(a), "pending_drafts": drafts, "connected_at": g.created_at, "last_used_at": a.last_used_at}


def _groups(db: Session, agent_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    if agent_ids:
        for gg, name in db.execute(select(AgentGroupGrant, Group.name).join(Group, Group.id == AgentGroupGrant.group_id).where(
                AgentGroupGrant.agent_id.in_(agent_ids), AgentGroupGrant.revoked_at.is_(None)).order_by(Group.name)):
            out.setdefault(gg.agent_id, []).append({"group_id": gg.group_id, "name": name, "scopes": gg.scopes})
    return out


def _pending(db: Session, owner_id: str) -> dict[str, int]:
    from . import drafts

    return drafts.pending_counts(db, owner_id)


def set_scopes(db: Session, owner_id: str, grant_id: str, scopes: list[str]) -> dict[str, Any]:
    """The member changes what one app may do. Its live tokens follow at once in both directions (the member decided it
    here, in Agora), so nothing has to be signed in again."""
    g = db.execute(select(OAuthGrant).where(OAuthGrant.id == grant_id).with_for_update()).scalar_one_or_none()
    if g is None or g.owner_id != owner_id or g.revoked_at is not None:
        raise NotFound("connection not found")
    if any(s not in service.SCOPES for s in scopes):
        raise BadRequest("unknown permission")
    allowed = sorted(set(scopes))
    if not allowed:
        raise BadRequest("choose at least one permission, or disconnect the app")
    before = sorted(g.scopes or [])
    if allowed != before:
        g.scopes = allowed
        now = utcnow()
        db.execute(update(ByoToken).where(ByoToken.oauth_grant_id == g.id, ByoToken.oauth_grant_version == g.version,
                                          ByoToken.revoked_at.is_(None), ByoToken.expires_at > now)
                   .values(scopes=allowed).execution_options(synchronize_session="fetch"))
        db.execute(update(OAuthRefresh).where(OAuthRefresh.grant_id == g.id, OAuthRefresh.grant_version == g.version,
                                              OAuthRefresh.revoked_at.is_(None), OAuthRefresh.expires_at > now)
                   .values(scopes=allowed).execution_options(synchronize_session="fetch"))
        db.flush()
        service.audit(db, g.agent_id, owner_id, "oauth.permissions_changed",
                      detail={"added": sorted(set(allowed) - set(before)), "removed": sorted(set(before) - set(allowed))})
    return next(c for c in of_owner(db, owner_id) if c["grant_id"] == g.id)
