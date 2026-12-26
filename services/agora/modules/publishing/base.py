"""The one router of this module (its routes are spread over three files) and the shared dependencies."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_member_human
from agora.core.db import get_db

from .views import journals_enabled

router = APIRouter(prefix="/publishing", tags=["publishing"])
DB = Annotated[Session, Depends(get_db)]
Me = Annotated[Principal, Depends(get_principal)]
Human = Annotated[Principal, Depends(require_member_human)]  # a person, never an AI agent


def journals_on() -> None:
    if not journals_enabled():
        raise HTTPException(status_code=404, detail="feature not enabled")
