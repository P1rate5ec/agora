"""OAuth grant versions and revocation for "Connect your AI" (split out of oauth.py; same behaviour).

A grant is the member's consent for one AI app. Its version is bumped whenever consent changes, which revokes every
refresh family and access token issued under the previous version.
"""
from __future__ import annotations

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from .models import ByoToken, OAuthGrant, OAuthRefresh, OAuthRequest


def _bump(db: Session, grant: OAuthGrant) -> None:
    """New grant version (atomic SQL increment) and revoke everything issued under the previous one."""
    if grant.id is not None:
        db.flush()
        revoke_grant_tokens(db, grant)
        grant.version = OAuthGrant.version + 1  # type: ignore[assignment]
        db.flush()
        db.refresh(grant, ["version"])
    else:
        grant.version = 1


def revoke_grant_tokens(db: Session, grant: OAuthGrant) -> None:
    """Revoke every refresh family and access token issued under this grant (any version)."""
    now = utcnow()
    legacy = (OAuthRefresh.grant_id.is_(None) & (OAuthRefresh.owner_id == grant.owner_id)
              & (OAuthRefresh.client_id == grant.client_id))
    families = set(db.execute(select(OAuthRefresh.family_id).where(or_(OAuthRefresh.grant_id == grant.id, legacy))).scalars())
    for fam in families:
        revoke_family(db, fam)
    db.execute(update(ByoToken).where(ByoToken.oauth_grant_id == grant.id, ByoToken.revoked_at.is_(None))
               .values(revoked_at=now).execution_options(synchronize_session="fetch"))
    db.flush()


def revoke_grant(db: Session, grant: OAuthGrant) -> None:
    """The member withdrew consent for this app: the grant and every token issued under it stop working."""
    _bump(db, grant)
    grant.revoked_at = utcnow()
    db.flush()


def retire_idle(db: Session, owner_id: str) -> int:
    """Disconnect the owner's AI apps whose sign-in has run out: no refresh token of the app is usable any more, so it
    cannot come back without the member approving it again. Returns how many."""
    from .revocation import disconnect_app

    now, n = utcnow(), 0
    for g in db.execute(select(OAuthGrant).where(OAuthGrant.owner_id == owner_id, OAuthGrant.revoked_at.is_(None))).scalars().all():
        alive = db.execute(select(OAuthRefresh.id).where(
            OAuthRefresh.grant_id == g.id, OAuthRefresh.revoked_at.is_(None), OAuthRefresh.used_at.is_(None),
            OAuthRefresh.expires_at > now).limit(1)).first()
        if alive is None and _waiting_code(db, g) is None:
            disconnect_app(db, owner_id, g.id)
            n += 1
    return n


def _waiting_code(db: Session, g: OAuthGrant) -> str | None:
    """A code the member just approved and the app has not exchanged yet."""
    return db.execute(select(OAuthRequest.id).where(
        OAuthRequest.owner_id == g.owner_id, OAuthRequest.client_id == g.client_id, OAuthRequest.status == "approved",
        OAuthRequest.expires_at > utcnow()).limit(1)).scalar_one_or_none()


def current_grant(db: Session, grant_id: str | None, owner_id: str, client_id: str, agent_id: str,
                  version: int | None) -> OAuthGrant | None:
    """The live grant a token or code was issued under, or None if it was revoked, replaced or changed since.
    Rows from before grant versioning carry no grant id/version: they are matched by (owner, client, agent) and
    their scopes are still intersected with the grant's current scopes."""
    if grant_id:
        g = db.get(OAuthGrant, grant_id)
    else:
        g = db.execute(select(OAuthGrant).where(OAuthGrant.owner_id == owner_id, OAuthGrant.client_id == client_id)).scalar_one_or_none()
    if g is None or g.revoked_at is not None or g.agent_id != agent_id or g.owner_id != owner_id:
        return None
    if version is not None and g.version != version:
        return None
    return g


def revoke_family(db: Session, family_id: str) -> None:
    now = utcnow()
    db.execute(update(OAuthRefresh).where(OAuthRefresh.family_id == family_id, OAuthRefresh.revoked_at.is_(None))
               .values(revoked_at=now).execution_options(synchronize_session="fetch"))
    ids = select(OAuthRefresh.access_token_id).where(OAuthRefresh.family_id == family_id, OAuthRefresh.access_token_id.is_not(None))
    db.execute(update(ByoToken).where(ByoToken.id.in_(ids), ByoToken.revoked_at.is_(None))
               .values(revoked_at=now).execution_options(synchronize_session="fetch"))
    db.flush()
