"""Recent sign-in check for sensitive vault actions (replacing an identity key).

`Principal` does not carry the token's `auth_time`, so this reads it from the bearer token itself. The token was
already verified by `get_principal` on the same request; `decode_token` verifies it again (JWKS keys are cached).
Keycloak puts `auth_time` (when the person last typed their credentials) in access tokens through the built-in
`basic` client scope. `iat` is only a fallback: a refreshed token gets a new `iat` without a new sign-in.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import Header

from agora.core.ids import utcnow

RECENT_AUTH = timedelta(minutes=5)
REAUTH_DETAIL = {"code": "reauth_required", "max_age": int(RECENT_AUTH.total_seconds()),
                 "message": "For your safety, sign in again (within the last 5 minutes) to replace your vault key."}


def _token(authorization: str | None) -> str | None:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    return authorization.split(" ", 1)[1].strip()


def auth_time_of(authorization: str | None) -> datetime | None:
    token = _token(authorization)
    if token is None:
        return None
    if token.startswith("dev:"):
        # Dev tokens (refused by core in production) are "fresh" unless they carry an `at=<unix time>` part,
        # which tests use to act as a stale session: dev:<user>:<roles>:at=<epoch>.
        for part in token.split(":")[3:]:
            if part.startswith("at="):
                try:
                    return datetime.fromtimestamp(int(part[3:]), UTC)
                except ValueError:
                    return None
        return utcnow()
    try:
        from agora.core.auth import decode_token

        claims = decode_token(token)
    except Exception:  # noqa: BLE001 - unreadable token: treat as not recent
        return None
    ts = claims.get("auth_time") or claims.get("iat")
    try:
        return datetime.fromtimestamp(int(ts), UTC) if ts else None
    except (TypeError, ValueError):
        return None


def is_recent(authorization: str | None, window: timedelta = RECENT_AUTH) -> bool:
    at = auth_time_of(authorization)
    return at is not None and utcnow() - at <= window + timedelta(seconds=30)  # 30 s clock skew


def recent_auth(authorization: str | None = Header(default=None)) -> bool:
    """FastAPI dependency: True when the caller signed in within the last few minutes."""
    return is_recent(authorization)
