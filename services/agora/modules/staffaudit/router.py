from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, require_admin, require_human, require_moderator
from agora.core.db import get_db
from agora.core.errors import Forbidden

from . import outbox_admin, safety_metrics, service

safety_metrics.install()

router = APIRouter(prefix="/staffaudit", tags=["staffaudit"])


def staff_human(p: Principal = Depends(require_moderator)) -> Principal:
    if p.is_agent:
        raise Forbidden("AI agents cannot do this; a human staff member must")
    return p


class GrantIn(BaseModel):
    action: str = Field(min_length=3, max_length=80)
    subject_user_ids: list[str] = Field(default_factory=list, max_length=50)
    resource_type: str = Field(default="", max_length=64)
    resource_id: str = Field(default="", max_length=128)
    reason: str = Field(min_length=service.MIN_REASON, max_length=1000)


@router.get("/me")
def my_accesses(p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    """Staff accesses to my data: when, which staff role, what action. Not who (see STAFF_ACCESS.md)."""
    return {"accesses": service.for_member(db, p.user_id), "two_person_rule": service.two_person_on()}


@router.get("/transparency")
def transparency(db: Session = Depends(get_db)) -> dict:
    """Public: counts by month and action. No identities."""
    return service.transparency(db)


@router.get("/log")
def staff_log(limit: int = 200, offset: int = 0, p: Principal = Depends(require_admin),
              db: Session = Depends(get_db)) -> list[dict]:
    service.record(db, p, "staffaudit.log_view", (), ("staffaudit_log", None))  # oversight reads are logged too
    return service.staff_log(db, limit, max(offset, 0))


@router.post("/break-glass", status_code=201)
def request_grant(body: GrantIn, p: Principal = Depends(staff_human), db: Session = Depends(get_db)) -> dict:
    g = service.request_grant(db, p, body.action, body.subject_user_ids, (body.resource_type, body.resource_id),
                              body.reason)
    return service.grant_view(g)


@router.get("/break-glass")
def pending_grants(p: Principal = Depends(staff_human), db: Session = Depends(get_db)) -> list[dict]:
    return [service.grant_view(g) for g in service.pending(db) if g.requester_id != p.user_id]


@router.post("/break-glass/{grant_id}/approve")
def approve(grant_id: str, p: Principal = Depends(staff_human), db: Session = Depends(get_db)) -> dict:
    return service.grant_view(service.decide_grant(db, p, grant_id, True))


@router.post("/break-glass/{grant_id}/deny")
def deny(grant_id: str, p: Principal = Depends(staff_human), db: Session = Depends(get_db)) -> dict:
    return service.grant_view(service.decide_grant(db, p, grant_id, False))


@router.get("/outbox/dead")
def dead_letters(p: Principal = Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    """Dead side-effect rows by kind: count, oldest, whether replay is allowed. No payloads, no keys."""
    out = outbox_admin.dead_counts(db)
    return {"total": sum(r["dead"] for r in out), "kinds": out}


@router.post("/outbox/dead/{item_id}/replay")
def replay_dead(item_id: str, p: Principal = Depends(require_admin), db: Session = Depends(get_db)) -> dict:
    """Put one dead item back to pending (audited). Money kinds answer 409: quarantined."""
    return outbox_admin.replay(db, p, item_id)


@router.get("/safety-checks")
def safety_checks(p: Principal = Depends(require_admin)) -> dict:
    """How often a safety rule (blocks, age, contact, visibility) could not be evaluated and failed closed, by check
    name, in this process since it started. Names and counts only."""
    return safety_metrics.snapshot()
