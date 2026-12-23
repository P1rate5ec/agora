"""Staff route to run the reconciliation now (it also runs daily as the `reconcile.nightly` worker job)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from agora.core.auth import Principal
from agora.core.db import get_db
from agora.modules.staffaudit import api as staffaudit

from . import service

router = APIRouter(prefix="/reconcile", tags=["reconcile"])


@router.post("/run")
def run(p: Principal = Depends(staffaudit.admin_human), db: Session = Depends(get_db)) -> dict[str, Any]:
    staffaudit.record(db, p, "reconcile.run", (), ("reconcile", None))
    return service.run_nightly(db)
