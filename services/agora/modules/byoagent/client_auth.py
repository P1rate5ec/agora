"""How an AI app proves who it is at the token endpoint.

- `none`: a public client. PKCE (S256, always required) and rotating refresh tokens protect it.
- `private_key_jwt`: the app signs a short-lived JWT with its own key and Agora checks it against the public keys the
  app publishes (RFC 7523 section 2.2; the MCP authorization spec, revision 2026-07-28: "Clients MAY use
  `private_key_jwt` for client authentication ... with appropriate JWKS configuration").

Which one applies: a client metadata document may list several methods (`token_endpoint_auth_methods_supported`) next
to the older single `token_endpoint_auth_method`. Hosted apps then use any method both sides list, so a document that
lists `none` may arrive without a signature: that is the app's own published choice. A document that offers ONLY
`private_key_jwt` must sign every token request; Agora never downgrades it to a public client. A signature that is sent
is always checked, also when `none` would do.
"""
from __future__ import annotations

import hashlib
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from . import cimd, service
from .models import OAuthAssertion, OAuthClient
from .oauth_urls import ASSERTION_ALGS, AUTH_METHODS, OAuthError, assertion_audiences

log = logging.getLogger("agora.byoagent.oauth")
ASSERTION_TYPE = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"
JWKS_CACHE = timedelta(hours=24)
JWKS_RETRY = timedelta(seconds=60)  # an unknown key id refetches the keys at most this often
MAX_LIFETIME = timedelta(hours=1)
MAX_KEYS = 20
LEEWAY_S = 30
MIN_RSA_BITS = 2048


def methods_in(doc: dict[str, Any]) -> list[str]:
    """The methods a client metadata document allows that Agora supports ([] = this client cannot sign in here)."""
    single, plural = doc.get("token_endpoint_auth_method"), doc.get("token_endpoint_auth_methods_supported")
    named = {m for m in plural if isinstance(m, str)} if isinstance(plural, list) else set()
    if isinstance(single, str):
        named.add(single)
    if not named:
        named = {"none"}  # nothing stated: metadata documents cannot hold a shared secret, so a public client
    if "private_key_jwt" in named and not (cimd.is_fetchable(doc.get("jwks_uri")) or _keys(doc.get("jwks"))):
        named.discard("private_key_jwt")
    return [m for m in AUTH_METHODS if m in named]


def _keys(jwks: Any) -> list[dict[str, Any]]:
    keys = jwks.get("keys") if isinstance(jwks, dict) else None
    if not isinstance(keys, list):
        return []
    return [k for k in keys[:MAX_KEYS] if isinstance(k, dict) and k.get("kty") in ("RSA", "EC", "OKP")]


def store(row: OAuthClient, doc: dict[str, Any]) -> None:
    """Copy the authentication part of a freshly fetched metadata document onto the client row."""
    uri = doc.get("jwks_uri") if cimd.is_fetchable(doc.get("jwks_uri")) else None
    if row.jwks_uri != uri or uri is None:
        row.jwks, row.jwks_fetched_at = None, None
    row.auth_methods, row.jwks_uri = methods_in(doc), uri
    if uri is None and _keys(doc.get("jwks")):
        row.jwks = {"keys": [_public(k) for k in _keys(doc["jwks"])]}


def _public(key: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in key.items() if k in ("kty", "kid", "use", "alg", "n", "e", "crv", "x", "y")}


def _refuse(why: str) -> OAuthError:
    return OAuthError("invalid_client", why, 401)


def _candidates(jwks: dict[str, Any] | None, kid: str | None) -> list[dict[str, Any]]:
    keys = [k for k in _keys(jwks) if k.get("use") in (None, "sig")]
    return [k for k in keys if k.get("kid") == kid] if kid else keys


def _load_keys(db: Session, client_id: str, kid: str | None, first_use: bool) -> list[dict[str, Any]]:
    row = db.execute(select(OAuthClient).where(OAuthClient.client_id == client_id)).scalar_one()
    found, uri = _candidates(row.jwks, kid), row.jwks_uri
    at = service._aware(row.jwks_fetched_at)
    age = utcnow() - at if at else None
    if uri is None or (found and age is not None and age < JWKS_CACHE) or (not found and age is not None and age < JWKS_RETRY):
        return found
    if first_use:  # as in oauth_clients.resolve_client: never hold a pooled connection during a remote fetch
        db.rollback()
    try:
        fresh = cimd.fetch_json(uri)
    except cimd.Busy:
        raise OAuthError("temporarily_unavailable", "the authorization server is busy; try again shortly", 503) from None
    row = db.execute(select(OAuthClient).where(OAuthClient.client_id == client_id)).scalar_one()
    row.jwks_fetched_at = utcnow()
    if _keys(fresh):
        row.jwks = {"keys": [_public(k) for k in _keys(fresh)]}
        found = _candidates(row.jwks, kid)
    db.flush()
    return found


def _verify(assertion: str, keys: list[dict[str, Any]], alg: str, client_id: str) -> dict[str, Any]:
    for key in keys:
        if key.get("alg") not in (None, alg):
            continue
        try:
            pub = jwt.PyJWK.from_dict(key, algorithm=alg)
            if getattr(pub.key, "key_size", MIN_RSA_BITS) < MIN_RSA_BITS and key["kty"] == "RSA":
                continue
            return jwt.decode(assertion, pub.key, algorithms=[alg], audience=assertion_audiences(), issuer=client_id,
                              leeway=LEEWAY_S, options={"require": ["exp", "iss", "sub", "aud", "jti"]})
        except (jwt.PyJWTError, ValueError, TypeError, KeyError):
            continue
    raise _refuse("the client assertion could not be verified")


def _once(db: Session, client_id: str, claims: dict[str, Any]) -> None:
    try:
        exp = datetime.fromtimestamp(float(claims["exp"]), UTC)
    except (OverflowError, ValueError, OSError):
        raise _refuse("the client assertion lives too long") from None
    if exp > utcnow() + MAX_LIFETIME:
        raise _refuse("the client assertion lives too long")
    digest = hashlib.sha256(f"{client_id}\n{claims['jti']}".encode()).hexdigest()
    try:
        with db.begin_nested():
            db.add(OAuthAssertion(jti_hash=digest, expires_at=exp + timedelta(seconds=LEEWAY_S)))
            db.flush()
    except IntegrityError:
        raise _refuse("the client assertion was already used") from None


def authenticate_client(db: Session, form: dict[str, str]) -> None:
    """Check the app's own authentication on a token request. Raises `invalid_client` (401). An unknown client is left
    to the grant check, which refuses it. Sets form["client_id"] from the assertion when the app sent only that."""
    first_use = not db.in_transaction() and not (db.new or db.dirty or db.deleted)
    assertion, header = form.get("client_assertion", ""), {}
    if assertion or form.get("client_assertion_type"):
        if form.get("client_assertion_type") != ASSERTION_TYPE or len(assertion) > 8_192:
            raise _refuse("unsupported client assertion")
        try:
            header = jwt.get_unverified_header(assertion)
            claimed = jwt.decode(assertion, options={"verify_signature": False}).get("sub")
        except (jwt.PyJWTError, ValueError):
            raise _refuse("the client assertion could not be read") from None
        if not form.get("client_id") and isinstance(claimed, str):
            form["client_id"] = claimed  # verified below: signature, iss and sub must all match this client
    client_id = form.get("client_id", "")
    row = db.execute(select(OAuthClient).where(OAuthClient.client_id == client_id)).scalar_one_or_none() if client_id else None
    if row is None:
        if assertion:
            raise _refuse("unknown client")
        return
    methods = row.auth_methods or ["none"]
    if not assertion:
        if "none" not in methods:
            raise _refuse("this app must sign its token requests (private_key_jwt)")
        return
    alg, kid = header.get("alg"), header.get("kid")
    if "private_key_jwt" not in methods or alg not in ASSERTION_ALGS:
        raise _refuse("this app is not set up to sign its token requests")
    claims = _verify(assertion, _load_keys(db, client_id, kid if isinstance(kid, str) else None, first_use), alg, client_id)
    if claims.get("sub") != client_id:
        raise _refuse("the client assertion names another client")
    _once(db, client_id, claims)
