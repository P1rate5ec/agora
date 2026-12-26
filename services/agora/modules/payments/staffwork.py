"""What staff decide: held webhooks, and requests to the pay-it-forward pool."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import events, groups
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import Group
from agora.core.notify import notify

from . import ledger, refundfail, splits
from .models import ContributionRequest, WebhookInbox

OPEN_ROWS = ("held", "dead")


def resolve_webhook(db: Session, row_id: str, action: str, note: str) -> WebhookInbox:
    """Close a held or dead webhook that a retry can never settle.

    credit_reported: the partner took a different amount than the checkout asked for; credit exactly what it reported.
    dismiss: a person settled it at the partner (for example by refunding); nothing is posted here.
    A refund that did not arrive has its own choices (refundfail.py): retry, paid_by_hand, dismiss."""
    row = db.execute(select(WebhookInbox).where(WebhookInbox.id == row_id).with_for_update()
                     .execution_options(populate_existing=True)).scalar_one_or_none()
    if row is None:
        raise NotFound("webhook not found")
    if row.status not in OPEN_ROWS:
        raise Conflict("this event is already settled")
    if row.kind == refundfail.KIND and row.result == refundfail.RESULT:
        return refundfail.decide(db, row, action, note)
    if action == "dismiss":
        row.status, row.last_error, row.processed_at = "ignored", f"dismissed: {note}"[:200], utcnow()
        db.flush()
        return row
    if row.kind != "paid" or row.result != "amount_mismatch" or not row.amount_minor or row.amount_minor <= 0:
        raise BadRequest("only a payment of a different amount can be credited this way")
    from .checkout import _find, apply_event

    c = _find(db, row)
    if c is None or c.status not in ("pending", "expired"):
        raise Conflict("this checkout is already settled")
    if row.currency and row.currency.upper() != c.currency.upper():
        raise BadRequest("the partner reported another currency: refund it there and dismiss this event")
    c.amount_minor = int(row.amount_minor)  # the checkout is now for what was really paid: refunds are capped by it
    db.flush()
    result = apply_event(db, row)
    if result != "paid":
        raise Conflict(f"could not credit it: {result or row.last_error}")
    row.status, row.result, row.last_error, row.processed_at = "processed", "credited_reported", note[:200], utcnow()
    db.flush()
    return row


# ---- the pay-it-forward pool: a group admin asks, Agora staff decide

def request_pool(db: Session, contribution_id: str, by: str) -> ContributionRequest:
    """The pool holds other people's donations, so a group cannot pay itself from it: this only records the request."""
    r = splits._lock_open(db, contribution_id)
    if r.pool_requested_at is None:
        r.pool_requested_by, r.pool_requested_at = by, utcnow()
        db.flush()
        events.publish(db, "payments.pool_requested", {"contribution_id": r.id, "group_id": r.group_id})
    return r


def pool_requests(db: Session) -> list[dict]:
    rows = list(db.execute(select(ContributionRequest).where(
        ContributionRequest.status == "open", ContributionRequest.pool_requested_at.is_not(None))
        .order_by(ContributionRequest.pool_requested_at).limit(200)).scalars())
    names = dict(db.execute(select(Group.id, Group.name).where(Group.id.in_({r.group_id for r in rows}))).all())
    out = []
    for d, r in zip(splits.contribution_dicts(db, rows), rows, strict=True):
        w = ledger.get_or_create(db, "pool", ledger.POOL_OWNER_ID, d["currency"])
        out.append({**d, "group_name": names.get(r.group_id, ""), "requested_by": r.pool_requested_by,
                    "requested_at": r.pool_requested_at.isoformat() if r.pool_requested_at else None,
                    "pool_balance_minor": ledger.balance(db, w.id)})
    return out


def decide_pool(db: Session, contribution_id: str, staff_id: str, approve: bool) -> ContributionRequest:
    r = splits._lock_open(db, contribution_id)
    if r.pool_requested_at is None:
        raise Conflict("nobody asked the pool for this share")
    if groups.is_member(db, r.group_id, staff_id):
        raise Forbidden("you are in this group: another staff member must decide")
    asked_by = r.pool_requested_by
    if approve:
        w = ledger.get_or_create(db, "pool", ledger.POOL_OWNER_ID, ledger.get_wallet(db, r.wallet_id).currency)
        if not splits.cover_from_pool(db, r.id, w.id):
            raise BadRequest("the pay-it-forward pool cannot cover this share right now")
    else:
        r.pool_requested_by = r.pool_requested_at = None
        db.flush()
    if asked_by:
        notify(db, asked_by, "payments.pool_decided",
               "The shared pool covered the share" if approve else "The shared pool could not cover the share",
               "The money is in the group's wallet." if approve else "The share is still open.",
               {"contribution_id": r.id, "group_id": r.group_id})
    return r
