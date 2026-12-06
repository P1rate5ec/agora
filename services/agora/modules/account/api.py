"""Functions other modules may call."""
from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_adult_human
from agora.core.db import get_db

from . import service
from .service import export_user_data  # noqa: F401  (the account module exports its own data too)


def provision_user(db: Session, user_id: str) -> None:
    service.provision_user(db, user_id)


def ban_user(db: Session, user_id: str, reason: str = "", by: str | None = None) -> bool:
    return service.ban(db, user_id, reason, by) is not None


def unban_user(db: Session, user_id: str, by: str | None = None) -> bool:
    return service.unban(db, user_id, by) is not None


def delete_account(db: Session, user_id: str) -> bool:
    return service.delete_account(db, user_id)


# --- 18+ gate (Agora is adults-only) ---------------------------------------------------------------------------
# Use on every member action that contacts other people or joins something: connect requests and accepting them,
# group create/invite/join, posting and following, DMs and introductions, help and advice requests, marketplace and
# deal actions. `AdultHuman` for actions an AI agent may never take; `Adult` where an agent may act for its owner
# (the owner must have confirmed). Core has require_adult_human; require_adult (agents allowed) lives here because
# core is not edited by modules (suggested core move: agora.core.auth.require_adult).
ADULT_DETAIL = "confirm you are 18 or older first (POST /v1/account/confirm-adult)"


def is_adult(db: Session, user_id: str) -> bool:
    """True when the member confirmed 18+; for an AI agent, when its owner did."""
    from agora.core.models import User

    u = db.get(User, user_id)
    if u is not None and u.is_agent:
        u = db.get(User, u.owner_user_id) if u.owner_user_id else None
    return bool(u is not None and u.adult_confirmed)


def require_adult(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> Principal:
    if not is_adult(db, p.user_id):
        raise HTTPException(status_code=403, detail=ADULT_DETAIL)
    return p


AdultHuman = Annotated[Principal, Depends(require_adult_human)]
Adult = Annotated[Principal, Depends(require_adult)]
