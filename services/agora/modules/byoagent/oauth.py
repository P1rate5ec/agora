""""Connect your AI": a small OAuth 2.1 authorization server so a member can add Agora to Claude, ChatGPT, an IDE or any
MCP client by pasting one URL and approving on Agora's own consent screen. No token copying.

Follows the MCP authorization spec (revisions 2025-11-25 and 2026-07-28): protected resource metadata (RFC 9728),
authorization server metadata (RFC 8414), PKCE S256 only, resource indicators (RFC 8707), Client ID Metadata Documents
and Dynamic Client Registration (RFC 7591), public clients and `private_key_jwt` clients (client_auth.py),
refresh-token rotation with reuse detection, revocation (RFC 7009).

Access tokens are ordinary `agt_` tokens (1 hour) for an agent identity that is created per member and AI app, so the
existing scopes, limits, audit and revoke all apply unchanged. This file: consent, codes and tokens. Around it:
oauth_urls.py (addresses, discovery), oauth_clients.py (apps), redirects.py, oauth_grants.py, connections.py.
"""
from __future__ import annotations

import base64
import hashlib
import secrets
from datetime import timedelta
from urllib.parse import urlencode, urlparse

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.crypto import same_secret
from agora.core.errors import BadRequest
from agora.core.ids import utcnow
from agora.core.models import User

from . import cimd, service
from .consent_checks import warnings_for
from .models import ByoAgent, ByoToken, OAuthClient, OAuthGrant, OAuthRefresh, OAuthRequest
from .oauth_clients import CIMD_CACHE, display_name, register_client, resolve_client  # noqa: F401
from .oauth_grants import _bump, current_grant, retire_idle, revoke_family, revoke_grant, revoke_grant_tokens  # noqa: F401
from .oauth_urls import (  # noqa: F401
    EXTRA_SCOPES,
    OAuthError,
    accepted_resources,
    issuer,
    mcp_url,
    protected_resource_metadata,
    resource_metadata_url,
    server_metadata,
    web_url,
)
from .redirects import is_loopback, is_native, redirect_matches, valid_redirect  # noqa: F401

MAX_STATE = 500
REQUEST_TTL = timedelta(minutes=20)  # long enough for a member who still has to sign in to Agora
CODE_TTL = timedelta(minutes=5)
ACCESS_TTL = timedelta(hours=1)
REFRESH_TTL = timedelta(days=60)
RETRY_WINDOW = timedelta(seconds=30)  # see _retry_lost_answer


# ---------------------------------------------------------------- authorize -> consent -> code

def start_authorization(db: Session, q: dict[str, str]) -> tuple[OAuthClient, OAuthRequest]:
    """Validate an /authorize request. Raises OAuthError with status 400 for errors that must not redirect
    (bad client or redirect_uri), and returns errors that may redirect as OAuthError with status 302."""
    try:
        client = resolve_client(db, q.get("client_id", ""))
    except cimd.Busy:
        raise OAuthError("temporarily_unavailable", "the authorization server is busy; try again shortly") from None
    if client is None:
        raise OAuthError("invalid_client", "unknown client_id")
    redirect = q.get("redirect_uri") or (client.redirect_uris[0] if len(client.redirect_uris) == 1 else "")
    if not redirect or not redirect_matches(client.redirect_uris, redirect):
        raise OAuthError("invalid_request", "redirect_uri is not registered for this client")
    req = OAuthRequest(client_id=client.client_id, redirect_uri=redirect, state=q.get("state", "")[:MAX_STATE],
                       code_challenge="", expires_at=utcnow() + REQUEST_TTL)

    def bounce(error: str, desc: str) -> OAuthError:
        e = OAuthError(error, desc, 302)
        e.redirect = error_redirect(req, error, desc)
        return e

    if len(q.get("state", "")) > MAX_STATE:  # never handed back changed: the app compares it with what it sent
        raise OAuthError("invalid_request", f"state may be at most {MAX_STATE} characters")
    if q.get("response_type") != "code":
        raise bounce("unsupported_response_type", "response_type must be code")
    if q.get("code_challenge_method") != "S256" or not 43 <= len(q.get("code_challenge", "")) <= 128:
        raise bounce("invalid_request", "PKCE with code_challenge_method S256 is required")
    resource = q.get("resource", "").rstrip("/")
    if resource and resource not in accepted_resources():
        raise bounce("invalid_target", "resource is not this MCP server")
    asked = [s for s in q.get("scope", "").split() if s]
    scopes = [s for s in asked if s in service.SCOPES] or list(service.DEFAULT_SCOPES)
    req.code_challenge, req.resource, req.scopes = q["code_challenge"], resource, sorted(set(scopes))
    db.add(req)
    db.flush()
    return client, req


def error_redirect(req: OAuthRequest, error: str, desc: str = "") -> str:
    params = {"error": error, "iss": issuer()}
    if desc:
        params["error_description"] = desc
    if req.state:
        params["state"] = req.state
    sep = "&" if "?" in req.redirect_uri else "?"
    return f"{req.redirect_uri}{sep}{urlencode(params)}"


def consent_url(req: OAuthRequest) -> str:
    return f"{web_url()}/connect-ai/authorize?{urlencode({'request': req.id})}"


def pending_request(db: Session, request_id: str) -> OAuthRequest:
    req = db.get(OAuthRequest, request_id)
    if req is None or req.status != "pending" or service._aware(req.expires_at) <= utcnow():
        raise OAuthError("invalid_request", "this sign-in request has expired; start again from your AI app", 404)
    return req


def describe(db: Session, req: OAuthRequest, owner_id: str | None = None) -> dict:
    """The consent screen's facts: the app's real identity (verified domain or self-registered), where the member is
    sent back to, every permission with its default and whether it is sensitive, and warnings. Never auto-approved:
    the member always decides."""
    client = db.execute(select(OAuthClient).where(OAuthClient.client_id == req.client_id)).scalar_one()
    host = urlparse(req.redirect_uri).hostname or ""
    before = _granted_before(db, owner_id, client.client_id)
    native = is_native(req.redirect_uri)
    return {"request_id": req.id, "client_name": display_name(client), "client_id": client.client_id,
            "client_kind": client.kind, "client_host": urlparse(client.client_id).hostname if client.kind == "cimd" else None,
            "verified": client.kind == "cimd", "warnings": warnings_for(db, client, host, owner_id, req.redirect_uri),
            "redirect_host": host, "redirect_uri": req.redirect_uri, "loopback": is_loopback(host), "native_app": native,
            "scopes": [{**service.scope_info(s), "requested": True, "granted_before": s in before}
                       for s in service.SCOPES if s in req.scopes],
            "optional_scopes": [{**service.scope_info(s), "default": False, "requested": False, "granted_before": s in before}
                                for s in service.SCOPES if s not in req.scopes],
            "expires_at": req.expires_at}


def _granted_before(db: Session, owner_id: str | None, client_id: str) -> set[str]:
    if not owner_id:
        return set()
    g = db.execute(select(OAuthGrant).where(OAuthGrant.owner_id == owner_id, OAuthGrant.client_id == client_id)).scalar_one_or_none()
    return set(g.scopes or []) if g is not None and g.revoked_at is None else set()


def _grant_for(db: Session, owner_id: str, client: OAuthClient) -> tuple[OAuthGrant, ByoAgent, bool]:
    """The member's one grant for this app with an active agent identity, created when missing; the flag says that
    the identity is new. (owner, app) is unique: when two approvals race, the second uses the first one's grant."""
    stmt = select(OAuthGrant).where(OAuthGrant.owner_id == owner_id, OAuthGrant.client_id == client.client_id)
    for _ in range(2):
        grant = db.execute(stmt.with_for_update().execution_options(populate_existing=True)).scalar_one_or_none()
        agent = db.get(ByoAgent, grant.agent_id) if grant else None
        if grant is not None and agent is not None and agent.status == "active":
            return grant, agent, False
        try:
            with db.begin_nested():
                agent = _new_agent(db, owner_id, client)
                if grant is None:
                    grant = OAuthGrant(owner_id=owner_id, client_id=client.client_id, agent_id=agent.id)
                    db.add(grant)
                grant.agent_id = agent.id
                db.flush()
            return grant, agent, True
        except IntegrityError:
            continue
    raise OAuthError("temporarily_unavailable", "please try again", 409)


def _new_agent(db: Session, owner_id: str, client: OAuthClient) -> ByoAgent:
    name = display_name(client)
    try:
        return service.create_agent(db, owner_id, name[:100], f"Connected through {name}")
    except BadRequest:
        if not retire_idle(db, owner_id):  # apps whose sign-in ran out make room first
            raise OAuthError("too_many_connections", "You have reached the number of AI apps you can connect. "
                             "Disconnect one you no longer use, then try again.") from None
        return service.create_agent(db, owner_id, name[:100], f"Connected through {name}")


def approve(db: Session, owner_id: str, request_id: str, scopes: list[str] | None) -> str:
    """Member approved: create or reuse the agent identity for (member, app), issue a one-time code, return the redirect.
    Without an explicit list only the ordinary permissions the app asked for are given, never a sensitive one.
    On an OAuthError the caller must roll back (the route does), so a failed approval leaves the request open."""
    req = pending_request(db, request_id)
    chosen = scopes if scopes is not None else [s for s in req.scopes if s in service.DEFAULT_SCOPES]
    allowed = sorted(set(chosen) & set(service.SCOPES))
    if not allowed:
        raise OAuthError("invalid_scope", "choose at least one permission")
    client = db.execute(select(OAuthClient).where(OAuthClient.client_id == req.client_id)).scalar_one()
    won = db.execute(update(OAuthRequest).where(OAuthRequest.id == req.id, OAuthRequest.status == "pending")
                     .values(status="approved").execution_options(synchronize_session=False)).rowcount == 1
    if not won:
        raise OAuthError("invalid_request", "this sign-in request was already answered", 409)
    grant, agent, fresh = _grant_for(db, owner_id, client)
    if grant.revoked_at is not None or sorted(grant.scopes or []) != allowed or fresh:
        # Scopes changed (or a revoked grant was renewed): bump the version so every token issued under the old consent
        # stops working at once, and revoke them outright so nothing keeps the old privilege.
        _bump(db, grant)
        grant.revoked_at = None
    grant.scopes = allowed
    code = "code_" + secrets.token_urlsafe(32)
    req.status, req.owner_id, req.agent_id, req.granted = "approved", owner_id, agent.id, allowed
    req.code_hash, req.expires_at = service._hash(code), utcnow() + CODE_TTL
    db.flush()
    service.audit(db, agent.id, owner_id, "oauth.approved", detail={"client": client.client_id[:200], "scopes": allowed})
    sep = "&" if "?" in req.redirect_uri else "?"
    params = {"code": code, "iss": issuer()}
    if req.state:
        params["state"] = req.state
    return f"{req.redirect_uri}{sep}{urlencode(params)}"


def deny(db: Session, request_id: str) -> str:
    req = pending_request(db, request_id)
    req.status = "denied"
    db.flush()
    return error_redirect(req, "access_denied", "the member declined")


# ---------------------------------------------------------------- token endpoint

def _pkce_ok(verifier: str, challenge: str) -> bool:
    if not 43 <= len(verifier) <= 128:
        return False
    digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return same_secret(challenge, digest)


def _issue(db: Session, agent: ByoAgent, grant: OAuthGrant, scopes: list[str], family: str | None = None,
           replaces: OAuthRefresh | None = None) -> dict:
    if agent.status != "active":
        raise OAuthError("invalid_grant", "this connection was revoked")
    scopes = sorted(set(scopes) & set(grant.scopes or []))  # never more than the member currently allows
    if not scopes:
        raise OAuthError("invalid_grant", "the member no longer allows any of these permissions; sign in again")
    tok, access = service.issue_token(db, agent, scopes, 1, label=f"oauth:{grant.client_id[:80]}")
    tok.expires_at = utcnow() + ACCESS_TTL
    tok.oauth_grant_id, tok.oauth_grant_version = grant.id, grant.version
    refresh = "rft_" + secrets.token_urlsafe(32)
    family = family or secrets.token_hex(16)
    row = OAuthRefresh(token_hash=service._hash(refresh), family_id=family, client_id=grant.client_id,
                       agent_id=agent.id, owner_id=agent.owner_id, scopes=scopes, access_token_id=tok.id,
                       grant_id=grant.id, grant_version=grant.version, expires_at=utcnow() + REFRESH_TTL)
    db.add(row)
    db.flush()
    if replaces is not None:
        replaces.replaced_by_id = row.id
        db.flush()
    return {"access_token": access, "token_type": "Bearer", "expires_in": int(ACCESS_TTL.total_seconds()),
            "refresh_token": refresh, "scope": " ".join(scopes), "_family": family}


def exchange_code(db: Session, form: dict[str, str]) -> dict:
    code, client_id = form.get("code", ""), form.get("client_id", "")
    if not code:
        raise OAuthError("invalid_grant", "code is invalid, used or expired")
    code_hash = service._hash(code)
    req = db.execute(select(OAuthRequest).where(OAuthRequest.code_hash == code_hash)
                     .execution_options(populate_existing=True)).scalar_one_or_none()
    if req is None or req.status != "approved":
        if req is not None and req.status == "used" and req.family_id:
            revoke_family(db, req.family_id)  # RFC 6749 4.1.2: a replayed code revokes what it issued
        raise OAuthError("invalid_grant", "code is invalid, used or expired")
    # Validate before consuming, so a request with the wrong client, redirect_uri or verifier leaves the code usable.
    if service._aware(req.expires_at) <= utcnow():
        raise OAuthError("invalid_grant", "code is invalid, used or expired")
    if client_id != req.client_id:
        raise OAuthError("invalid_grant", "code was issued to another client")
    if form.get("redirect_uri") and form["redirect_uri"] != req.redirect_uri:
        raise OAuthError("invalid_grant", "redirect_uri does not match")
    if not _pkce_ok(form.get("code_verifier", ""), req.code_challenge):
        raise OAuthError("invalid_grant", "PKCE verification failed")
    resource = form.get("resource", "").rstrip("/")
    if resource and resource not in accepted_resources():
        raise OAuthError("invalid_target", "resource is not this MCP server")
    # Then consume atomically: exactly one concurrent exchange can flip approved -> used (row lock on Postgres, write
    # lock on SQLite); every other one sees rowcount 0 and fails. Single use whatever happens next.
    won = db.execute(update(OAuthRequest).where(OAuthRequest.id == req.id, OAuthRequest.status == "approved")
                     .values(status="used").execution_options(synchronize_session=False)).rowcount == 1
    if not won:
        raise OAuthError("invalid_grant", "code is invalid, used or expired")
    req.status = "used"
    agent = db.get(ByoAgent, req.agent_id or "")
    grant = current_grant(db, None, req.owner_id or "", req.client_id, req.agent_id or "", None)
    if agent is None or grant is None:
        raise OAuthError("invalid_grant", "connection not found")
    out = _issue(db, agent, grant, list(req.granted))
    req.family_id = out.pop("_family")
    db.flush()
    return out


def _retry_lost_answer(db: Session, row: OAuthRefresh) -> bool:
    """An app that never received the answer to its refresh asks again with the old token. That is allowed only when it
    cannot hide a stolen token: within RETRY_WINDOW of the rotation AND while neither token of the lost answer was
    used. Those two are withdrawn before new ones are issued, so a family never has two live branches, and whoever
    still holds a withdrawn one ends the family by presenting it. True when the caller may issue a replacement."""
    db.refresh(row)
    if row.revoked_at is not None or row.used_at is None or service._aware(row.used_at) < utcnow() - RETRY_WINDOW:
        return False
    child = db.get(OAuthRefresh, row.replaced_by_id) if row.replaced_by_id else None
    if child is None:
        return False
    now = utcnow()
    unused = db.execute(update(OAuthRefresh).where(OAuthRefresh.id == child.id, OAuthRefresh.used_at.is_(None),
                                                   OAuthRefresh.revoked_at.is_(None))
                        .values(revoked_at=now).execution_options(synchronize_session=False)).rowcount == 1
    if not unused:
        return False
    return db.execute(update(ByoToken).where(ByoToken.id == child.access_token_id, ByoToken.last_used_at.is_(None),
                                             ByoToken.revoked_at.is_(None))
                      .values(revoked_at=now).execution_options(synchronize_session=False)).rowcount == 1


def refresh(db: Session, form: dict[str, str]) -> dict:
    token, client_id = form.get("refresh_token", ""), form.get("client_id", "")
    row = db.execute(select(OAuthRefresh).where(OAuthRefresh.token_hash == service._hash(token))).scalar_one_or_none() if token else None
    if row is None or row.client_id != client_id or service._aware(row.expires_at) <= utcnow():
        raise OAuthError("invalid_grant", "refresh token is invalid or expired")
    if row.revoked_at is not None:
        revoke_family(db, row.family_id)  # a withdrawn token came back: whatever its family still has ends too
        raise OAuthError("invalid_grant", "refresh token is invalid or expired")
    # Rotate atomically: only the request whose UPDATE matches (still unused, unrevoked) may continue. A loser is a
    # replay of a rotated token (or a race with one): unless it is a provable retry, assume theft and end the family.
    won = db.execute(update(OAuthRefresh).where(OAuthRefresh.id == row.id, OAuthRefresh.used_at.is_(None),
                                                OAuthRefresh.revoked_at.is_(None))
                     .values(used_at=utcnow()).execution_options(synchronize_session=False)).rowcount == 1
    if not won and not _retry_lost_answer(db, row):
        revoke_family(db, row.family_id)
        raise OAuthError("invalid_grant", "refresh token was already used; sign in again")
    db.refresh(row)
    agent = db.get(ByoAgent, row.agent_id)
    owner = db.get(User, row.owner_id)
    if agent is None or owner is None or owner.status != "active":  # audit N17: no refresh for inactive owners
        revoke_family(db, row.family_id)
        raise OAuthError("invalid_grant", "connection not found")
    grant = current_grant(db, row.grant_id, row.owner_id, row.client_id, row.agent_id, row.grant_version)
    if grant is None:  # consent was reduced or withdrawn since this token was issued
        revoke_family(db, row.family_id)
        raise OAuthError("invalid_grant", "the member changed or withdrew this connection; sign in again")
    asked = form.get("scope", "").split()
    scopes = [s for s in row.scopes if not asked or s in asked]
    out = _issue(db, agent, grant, scopes or list(row.scopes), family=row.family_id, replaces=row)
    out.pop("_family")
    return out


def revoke(db: Session, token: str) -> None:
    """RFC 7009: always succeeds from the caller's view."""
    if token.startswith("rft_"):
        row = db.execute(select(OAuthRefresh).where(OAuthRefresh.token_hash == service._hash(token))).scalar_one_or_none()
        if row is not None:
            revoke_family(db, row.family_id)
    elif token.startswith(service.TOKEN_PREFIX):
        t = db.execute(select(ByoToken).where(ByoToken.token_hash == service._hash(token))).scalar_one_or_none()
        if t is not None and t.revoked_at is None:
            t.revoked_at = utcnow()
            db.flush()
