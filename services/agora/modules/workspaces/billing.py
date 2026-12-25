"""Charging the group wallet once per 30-day period, through `payments.api` (missing: no server, never a free one)."""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import states
from .models import Workspace, WorkspaceCharge

log = logging.getLogger("agora.workspaces")
WINDOWS_MARKUP_PERCENT = 20  # Windows servers cost the provider's price plus this


def windows_price(provider_minor: int) -> int:
    """Provider price + 20%, in whole minor units, half a cent rounded up. Integers only."""
    return (provider_minor * (100 + WINDOWS_MARKUP_PERCENT) + 50) // 100


def ensure_wallet(db: Session, ws: Workspace) -> str | None:
    if ws.wallet_id:
        return ws.wallet_id
    try:
        from agora.modules.payments import api as payments
    except ImportError:
        return None
    ws.wallet_id = payments.get_or_create_wallet(db, "group", ws.group_id, ws.currency)["wallet_id"]
    return ws.wallet_id


def balance(db: Session, ws: Workspace) -> int:
    wid = ensure_wallet(db, ws)
    if wid is None:
        return 0
    from agora.modules.payments import api as payments

    return int(payments.wallet_balance(db, wid))


def _charges(db: Session, ws: Workspace) -> list[WorkspaceCharge]:
    return list(db.scalars(select(WorkspaceCharge).where(WorkspaceCharge.workspace_id == ws.id)
                           .order_by(WorkspaceCharge.period)))


def charge_period(db: Session, ws: Workspace) -> bool:
    """Charge the period `ws.billing_period` once. Returns True if that period is (now) paid."""
    period = ws.billing_period
    existing = db.scalar(select(WorkspaceCharge.id).where(WorkspaceCharge.workspace_id == ws.id,
                                                          WorkspaceCharge.period == period))
    if existing is None:
        wid = ensure_wallet(db, ws)
        if wid is None:
            return False
        from agora.modules.payments import api as payments

        key = f"workspace:{ws.id}:period:{period}"
        memo = f"Workspace server, period {period + 1} ({ws.provider} {ws.plan})"
        if not payments.charge_wallet(db, wid, ws.monthly_price_minor, memo, key):
            return False
        db.add(WorkspaceCharge(workspace_id=ws.id, period=period, amount_minor=ws.monthly_price_minor,
                               idempotency_key=key))
        states.audit(db, ws, "charged", details={"period": period, "amount_minor": ws.monthly_price_minor})
    ws.billing_period = period + 1
    return True


def refund_unserved(db: Session, ws: Workspace) -> int:
    """The group paid but no server was ever started (`paid_until` never set): put the money back in its wallet.
    Idempotent (one credit key per charge). Returns the amount."""
    if ws.paid_until is not None:
        return 0
    total = 0
    for c in _charges(db, ws):
        from agora.modules.payments import api as payments

        payments.credit_wallet(db, ensure_wallet(db, ws), c.amount_minor, "Refund: the workspace server never started",
                               f"workspace:{ws.id}:refund:{c.period}", source="refund")
        total += c.amount_minor
    if total:
        states.audit(db, ws, "refunded", details={"amount_minor": total})
    return total
