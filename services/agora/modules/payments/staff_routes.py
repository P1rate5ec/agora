"""Staff routes: the webhook inbox, requests to the shared pool, the ledger check. Admins who are people only; every
look and every decision is written to the staff audit log."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.auth import Principal
from agora.core.db import get_db
from agora.modules.staffaudit import api as staffaudit

from . import inbox, integrity, refundfail, splits, staffwork
from .models import WebhookInbox
from .schemas import PoolDecisionIn, ResolveIn

router = APIRouter(prefix="/payments", tags=["payments"])


@router.get("/admin/webhooks")
def list_webhooks(status: Literal["pending", "processed", "ignored", "held", "dead"] = "dead", limit: int = 100,
                  db: Session = Depends(get_db), p: Principal = Depends(staffaudit.admin_human)) -> list[dict]:
    """Staff: the webhook inbox, dead letters by default (unknown checkouts, amount mismatches, failures)."""
    rows = db.execute(select(WebhookInbox).where(WebhookInbox.status == status)
                      .order_by(WebhookInbox.received_at.desc()).limit(min(max(limit, 1), 500))).scalars().all()
    staffaudit.record(db, p, "payments.webhooks_view", (), ("payments_webhooks", status))
    return [{**inbox.inbox_dict(r), **refundfail.choices(db, r)} for r in rows]


@router.post("/admin/webhooks/{row_id}/retry")
def retry_webhook(row_id: str, db: Session = Depends(get_db), p: Principal = Depends(staffaudit.admin_human)) -> dict:
    """Staff: retry a dead-lettered or held webhook after fixing its cause (its credit is applied at most once)."""
    staffaudit.record(db, p, "payments.webhook_retry", (), ("payments_webhook", row_id))
    return inbox.inbox_dict(inbox.retry_dead(db, row_id))


@router.post("/admin/webhooks/{row_id}/resolve")
def resolve_webhook(row_id: str, body: ResolveIn, db: Session = Depends(get_db),
                    p: Principal = Depends(staffaudit.admin_human)) -> dict:
    """Staff: close an event a retry cannot settle: credit the amount the partner reported, or dismiss it."""
    staffaudit.record(db, p, f"payments.webhook_{body.action}", (), ("payments_webhook", row_id), body.note)
    return inbox.inbox_dict(staffwork.resolve_webhook(db, row_id, body.action, body.note))


@router.get("/admin/pool-requests")
def pool_requests(db: Session = Depends(get_db), p: Principal = Depends(staffaudit.admin_human)) -> list[dict]:
    """Staff: shares a group admin asked the pay-it-forward pool to cover, oldest first."""
    return staffaudit.audited(db, p, "payments.pool_requests_view", staffwork.pool_requests(db))


@router.post("/admin/pool-requests/{contribution_id}/decide")
def decide_pool(contribution_id: str, body: PoolDecisionIn, db: Session = Depends(get_db),
                p: Principal = Depends(staffaudit.admin_human)) -> dict:
    r = staffwork.decide_pool(db, contribution_id, p.user_id, body.approve)
    staffaudit.record(db, p, f"payments.pool_{'approve' if body.approve else 'decline'}", [r.user_id],
                      ("payments_contribution", r.id), body.note)
    return splits.contribution_dicts(db, [r])[0]


@router.get("/admin/ledger-check")
def ledger_check(db: Session = Depends(get_db), p: Principal = Depends(staffaudit.admin_human)) -> dict:
    """Staff: does every posting balance and does every top-up match the ledger? Read-only."""
    staffaudit.record(db, p, "payments.ledger_check", (), ("payments_ledger", "all"))
    return integrity.check(db)
