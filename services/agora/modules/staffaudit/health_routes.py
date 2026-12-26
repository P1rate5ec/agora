"""Staff route of the "Health" screen (health.py). Counts and route templates only."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from agora.core import metrics
from agora.core.auth import Principal
from agora.core.db import get_db

from . import health
from .api import staff_human

router = APIRouter()


@router.get("/health")
def service_health(p: Principal = Depends(staff_human), db: Session = Depends(get_db)) -> dict:
    """Status in plain words, slowest routes, error rate, queues and each new feature's first week."""
    metrics.flush_now()  # include what this API process has counted in the last minute
    return health.view(db)
