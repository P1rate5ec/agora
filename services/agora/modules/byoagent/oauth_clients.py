"""The AI apps Agora's sign-in knows: self-registered (RFC 7591) or described by a Client ID Metadata Document."""
from __future__ import annotations

import secrets
from datetime import timedelta
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from . import cimd, client_auth, service
from .consent_checks import clean_client_name, impersonates_agora
from .models import OAuthClient
from .oauth_urls import OAuthError
from .redirects import valid_redirect

CIMD_CACHE = timedelta(hours=24)
MAX_REDIRECTS = 10


def _by_id(db: Session, client_id: str) -> OAuthClient | None:
    return db.execute(select(OAuthClient).where(OAuthClient.client_id == client_id)).scalar_one_or_none()


def register_client(db: Session, body: dict) -> OAuthClient:
    """Dynamic registration. The server may replace what a client asked for and tells it what it got (RFC 7591 section
    3.2.1), so redirect addresses Agora cannot serve are left out and every client becomes a public PKCE client;
    only a request with no usable address, or a name that pretends to be Agora, is refused."""
    uris = body.get("redirect_uris")
    usable = list(dict.fromkeys(u for u in uris[:50] if isinstance(u, str) and valid_redirect(u))) if isinstance(uris, list) else []
    if not usable:
        raise OAuthError("invalid_redirect_uri", "redirect_uris must hold an https or loopback http URL")
    name = clean_client_name(body.get("client_name"))
    if impersonates_agora(name):
        raise OAuthError("invalid_client_metadata", "client_name may not use the name Agora")
    c = OAuthClient(client_id="cli_" + secrets.token_urlsafe(18), kind="dcr", client_name=name,
                    client_uri=str(body.get("client_uri") or "")[:500], redirect_uris=usable[:MAX_REDIRECTS],
                    auth_methods=["none"])
    db.add(c)
    db.flush()
    return c


def resolve_client(db: Session, client_id: str) -> OAuthClient | None:
    # True when this is the request's first DB use: then only our own SELECT is in the transaction and rolling it back
    # (to release the connection during the remote fetch) loses nothing. Checked BEFORE the SELECT, which autoflushes.
    first_use = not db.in_transaction() and not (db.new or db.dirty or db.deleted)
    row = _by_id(db, client_id)
    if row is not None and row.kind == "dcr":
        return row
    if not cimd.is_cimd_client_id(client_id):
        return None
    if row is not None and row.fetched_at is not None and service._aware(row.fetched_at) > utcnow() - CIMD_CACHE:
        return row
    # Release the pooled DB connection before the (up to 10 s) remote fetch so slow metadata hosts cannot pin the pool.
    # Its only caller, the unauthenticated /authorize, calls this first; otherwise keep the transaction (still bounded).
    if first_use:
        db.rollback()
    doc = cimd.fetch(client_id)  # may raise cimd.Busy
    if doc is None:
        return None
    row = _by_id(db, client_id) or _insert(db, client_id)
    name = clean_client_name(doc.get("client_name"))
    row.client_name = (urlparse(client_id).hostname or "") if not name or impersonates_agora(name) else name
    row.client_uri = str(doc.get("client_uri") or "")[:500]
    row.redirect_uris = [u for u in doc["redirect_uris"] if valid_redirect(u)][:MAX_REDIRECTS]
    row.fetched_at = utcnow()
    client_auth.store(row, doc)
    db.flush()
    return row


def _insert(db: Session, client_id: str) -> OAuthClient:
    """The new app's row; when a parallel first sign-in inserted it a moment ago, that one."""
    try:
        with db.begin_nested():
            row = OAuthClient(client_id=client_id, kind="cimd")
            db.add(row)
            db.flush()
            return row
    except IntegrityError:
        return db.execute(select(OAuthClient).where(OAuthClient.client_id == client_id)
                          .execution_options(populate_existing=True)).scalar_one()


def display_name(c: OAuthClient) -> str:
    return c.client_name or urlparse(c.client_id).hostname or "an AI app"
