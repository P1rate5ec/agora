"""Provider reconciliation for checkouts (Kimi audit C5): repair webhooks that never arrived.

The webhook inbox (inbox.py) never loses an event that REACHED Agora. This job covers the other case: the provider
never delivered it (endpoint down for longer than the provider retries, webhook disabled by mistake). For every
checkout still `pending` after MIN_AGE and younger than MAX_AGE it asks the provider for the checkout's state and,
when the provider says paid or expired, stores a synthetic inbox row and applies it through the same idempotent
path as a real webhook (`checkout.apply_event`). A real webhook that arrives later finds the checkout settled and
posts nothing twice (ledger operation "checkout:<id>" is unique).

The amount check is the webhook's: a provider-reported amount or currency that differs is held for staff review,
never credited. Provider errors are logged and retried on the next run; nothing is guessed.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from . import inbox
from .models import Checkout, WebhookInbox
from .providers import get_provider

log = logging.getLogger("agora.payments")
MIN_AGE = timedelta(minutes=15)  # give the webhook its normal chance first
MAX_AGE = timedelta(days=4)  # one day past the provider's own three-day retry window
BATCH = 100


def _event_id(checkout_id: str, kind: str) -> str:
    return f"reconcile:{checkout_id}:{kind}"


def reconcile_one(db: Session, checkout_id: str, now: datetime | None = None) -> str:
    """Ask the provider about one pending checkout. Returns: skipped | open | stored:<inbox status>."""
    c = db.get(Checkout, checkout_id)
    if c is None or c.status != "pending" or not c.provider_ref:
        return "skipped"
    try:
        provider = get_provider(c.provider)
    except LookupError:
        return "skipped"  # provider no longer configured: staff see the pending checkout, nothing is guessed
    retrieve = getattr(provider, "retrieve_checkout", None)
    if retrieve is None:
        return "skipped"
    ev = retrieve(c.provider_ref)
    if ev is None or ev.kind not in ("paid", "expired"):
        return "open"
    if ev.checkout_id and ev.checkout_id != c.id:
        log.error("payments reconcile: provider returned another checkout for ref of %s; ignored", c.id)
        return "skipped"
    eid = _event_id(c.id, ev.kind)
    q = select(WebhookInbox).where(WebhookInbox.provider == c.provider, WebhookInbox.event_id == eid)
    row = db.execute(q).scalar_one_or_none()
    if row is None:
        row = WebhookInbox(provider=c.provider, event_id=eid, kind=ev.kind, raw_type="reconcile", checkout_id=c.id,
                           provider_ref=c.provider_ref[:200],
                           amount_minor=int(ev.amount_minor) if ev.amount_minor is not None else None,
                           currency=(ev.currency or "")[:8], status="pending", result="", attempts=0,
                           received_at=now or utcnow())
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()
        except IntegrityError:  # another worker stored the same reconciliation first
            row = db.execute(q).scalar_one()
    row = inbox.process(db, row.id, now)
    log.info("payments reconcile: checkout %s is %s at the provider (inbox %s)", c.id, ev.kind, row.status)
    return f"stored:{row.status}"


def reconcile_pending(db: Session, now: datetime | None = None, limit: int = BATCH) -> dict:
    """Worker job: reconcile pending checkouts with their provider, oldest first, each in its own savepoint."""
    from agora.jobs import each_item

    now = now or utcnow()
    ids = db.execute(select(Checkout.id).where(Checkout.status == "pending", Checkout.provider_ref != "",
                                               Checkout.created_at <= now - MIN_AGE,
                                               Checkout.created_at >= now - MAX_AGE)
                     .order_by(Checkout.created_at).limit(limit)).scalars().all()
    counts: dict[str, int] = {}
    for cid in ids:
        outcome = ["error"]
        with each_item(db, f"payments reconcile {cid}"):
            outcome[0] = reconcile_one(db, cid, now)
        counts[outcome[0]] = counts.get(outcome[0], 0) + 1
    return {"checked": len(ids), **counts}
