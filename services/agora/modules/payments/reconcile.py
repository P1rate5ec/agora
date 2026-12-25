"""Provider reconciliation for checkouts (Kimi audit C5): repair webhooks that never arrived.

The webhook inbox (inbox.py) never loses an event that REACHED Agora. This job covers the other case: the provider
never delivered it (endpoint down for longer than the provider retries, webhook disabled by mistake). For every
checkout still `pending` after MIN_AGE and younger than MAX_AGE it asks the provider for the checkout's state and,
when the provider says paid or expired, stores a synthetic inbox row and applies it through the same idempotent
path as a real webhook (`checkout.apply_event`). A real webhook that arrives later finds the checkout settled and
posts nothing twice (ledger operation "checkout:<id>" is unique).

The amount check is the webhook's: a provider-reported amount or currency that differs is held for staff review,
never credited. Money that went back before the answer is settled in the same step: a refund the provider reports is
debited right after the credit (the same end state as if both webhooks had arrived), and a dispute, or a refund whose
amount is unclear, is held for staff. Provider errors are logged and retried on a later run; nothing is guessed.

Fair and bounded: a run takes at most BATCH checkouts, never-checked ones first and then the longest-waiting. Each is
stamped and committed before its provider call, so abandoned or failing checkouts go to the back of the queue and a
second worker with the same list moves on to the next one.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

import httpx
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.ids import utcnow

from . import inbox
from .models import Checkout, WebhookInbox
from .providers import WebhookEvent, get_provider

log = logging.getLogger("agora.payments")
MIN_AGE = timedelta(minutes=15)  # give the webhook its normal chance first
MAX_AGE = timedelta(days=4)  # one day past the provider's own three-day retry window
BATCH = 100
RAW_TYPE = "reconcile"


def _event_id(checkout_id: str, kind: str) -> str:
    return f"reconcile:{checkout_id}:{kind}"


def _ask(db: Session, c: Checkout) -> WebhookEvent | None | str:
    """The provider's "paid"/"expired" answer; None while the checkout is open there; "skipped" when it cannot say."""
    if not c.provider_ref:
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
        return None
    if ev.checkout_id and ev.checkout_id != c.id:
        log.error("payments reconcile: provider returned another checkout for ref of %s; ignored", c.id)
        return "skipped"
    return ev


def _store(db: Session, c: Checkout, kind: str, amount_minor: int | None, currency: str, now: datetime,
           ev: WebhookEvent | None = None) -> WebhookInbox:
    """The inbox row for this checkout and kind (one each). A row nobody applied yet takes the provider's newest figures."""
    eid = _event_id(c.id, kind)
    q = select(WebhookInbox).where(WebhookInbox.provider == c.provider, WebhookInbox.event_id == eid)
    row = db.execute(q).scalar_one_or_none()
    amount = int(amount_minor) if amount_minor is not None else None
    if row is None:
        row = WebhookInbox(provider=c.provider, event_id=eid, kind=kind, raw_type=RAW_TYPE, checkout_id=c.id,
                           provider_ref=c.provider_ref[:200], amount_minor=amount, currency=(currency or "")[:8],
                           payment_ref=(ev.payment_ref if ev else "")[:200], detail=(ev.detail if ev else "")[:128],
                           status="pending", result="", attempts=0, received_at=now)
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()
            return row
        except IntegrityError:  # another worker stored the same reconciliation first
            row = db.execute(q).scalar_one()
    row = db.execute(q.with_for_update().execution_options(populate_existing=True)).scalar_one()
    if row.status in ("pending", "held", "dead"):
        row.amount_minor, row.currency = amount, (currency or "")[:8]
        db.flush()
    return row


def _hold(row: WebhookInbox, reason: str) -> None:
    if row.status == "pending":
        row.status, row.result, row.last_error = "held", reason, reason
        log.error("payments reconcile: checkout %s held for staff review: %s (inbox=%s)", row.checkout_id, reason, row.id)


def _settle(db: Session, c: Checkout, ev: WebhookEvent, now: datetime, release: bool = False) -> WebhookInbox:
    """Store the provider's answer and apply it: the payment first, then whatever of it was already refunded.
    `release` (a staff retry) gives held and dead rows another go with the new answer."""
    row = _store(db, c, ev.kind, ev.amount_minor, ev.currency, now, ev)
    # Stored together with the payment: if applying either fails now, the inbox worker still applies both.
    refund = _store(db, c, "refunded", ev.refunded_minor, ev.currency, now) if ev.refunded_minor else None
    if release:
        for r in (row, refund):
            if r is not None and r.status in ("held", "dead"):
                r.status, r.received_at, r.attempts = "pending", now, 0
    if ev.hold:
        _hold(row, ev.hold)
    db.flush()
    row = inbox.process(db, row.id, now)
    if refund is not None:
        if row.status == "held":
            _hold(refund, row.result)
            db.flush()
        else:
            inbox.process(db, refund.id, now)
    return row


def reconcile_one(db: Session, checkout_id: str, now: datetime | None = None) -> str:
    """Ask the provider about one pending checkout. Returns: skipped | open | stored:<inbox status>."""
    c = db.get(Checkout, checkout_id)
    if c is None or c.status != "pending":
        return "skipped"
    ev = _ask(db, c)
    if ev is None or isinstance(ev, str):
        return ev or "open"
    row = _settle(db, c, ev, now or utcnow())
    log.info("payments reconcile: checkout %s is %s at the provider (inbox %s)", c.id, ev.kind, row.status)
    return f"stored:{row.status}"


def recheck(db: Session, row: WebhookInbox) -> bool:
    """Staff retry of a held or dead reconciliation: ask the provider again first, because what it said then may have
    changed (a dispute decided, another refund), and settle on the new answer. False when the checkout was settled
    another way meanwhile: the caller applies the stored row, which posts nothing twice."""
    c = db.get(Checkout, row.checkout_id)
    if c is None or c.status not in ("pending", "expired"):
        return False
    try:
        ev = _ask(db, c)
    except httpx.HTTPError as exc:
        row.last_error = f"provider_{type(exc).__name__}"[:200]
        db.flush()
        return True
    if not isinstance(ev, WebhookEvent) or ev.kind != ("paid" if row.kind == "refunded" else row.kind):
        row.last_error = "provider_answer_changed"
        db.flush()
        return True
    _drop_stale_refund(db, c, ev)
    _settle(db, c, ev, utcnow(), release=True)
    return True


def _drop_stale_refund(db: Session, c: Checkout, ev: WebhookEvent) -> None:
    """A refund reported earlier and still waiting for staff, but gone from the provider's new answer (it failed)."""
    if ev.refunded_minor:
        return
    db.execute(update(WebhookInbox).where(
        WebhookInbox.provider == c.provider, WebhookInbox.event_id == _event_id(c.id, "refunded"),
        WebhookInbox.status.in_(("held", "dead", "pending"))).values(status="ignored", result="refund_gone")
        .execution_options(synchronize_session="fetch"))


def _claim(db: Session, checkout_id: str, seen: datetime | None, now: datetime) -> bool:
    """Stamp one checkout as taken up now; False when another worker took it (or it was settled) since `seen`."""
    same = Checkout.reconciled_at.is_(None) if seen is None else Checkout.reconciled_at == seen
    res = db.execute(update(Checkout).where(Checkout.id == checkout_id, Checkout.status == "pending", same)
                     .values(reconciled_at=now).execution_options(synchronize_session=False))
    return res.rowcount == 1


def reconcile_pending(db: Session, now: datetime | None = None, limit: int = BATCH) -> dict:
    """Worker job: reconcile up to `limit` pending checkouts, longest-waiting first, each in its own savepoint."""
    from agora.jobs import commit_point, each_item

    now = now or utcnow()
    due = db.execute(select(Checkout.id, Checkout.reconciled_at).where(
        Checkout.status == "pending", Checkout.provider_ref != "", Checkout.created_at <= now - MIN_AGE,
        Checkout.created_at >= now - MAX_AGE)
        .order_by(Checkout.reconciled_at.is_not(None), Checkout.reconciled_at, Checkout.created_at)
        .limit(limit)).all()
    counts: dict[str, int] = {}
    checked = 0
    for cid, seen in due:
        if not _claim(db, cid, seen, now):
            continue
        commit_point(db)  # durable (and its row lock released) before the slow provider call
        checked += 1
        outcome = ["error"]
        with each_item(db, f"payments reconcile {cid}"):
            outcome[0] = reconcile_one(db, cid, now)
        counts[outcome[0]] = counts.get(outcome[0], 0) + 1
    return {"checked": checked, **counts, **_close_stale(db, now, limit)}


def _close_stale(db: Session, now: datetime, limit: int) -> dict[str, int]:
    """A checkout still open after MAX_AGE is asked about one last time and then shown as not completed, instead of
    "waiting" for ever. A payment that turns up later is still credited; a provider error leaves it for the next run."""
    from agora.jobs import each_item

    held = select(WebhookInbox.checkout_id).where(WebhookInbox.status == "held", WebhookInbox.checkout_id != "")
    ids = db.execute(select(Checkout.id).where(
        Checkout.status == "pending", Checkout.created_at < now - MAX_AGE, Checkout.id.not_in(held))
        .order_by(Checkout.created_at).limit(limit)).scalars().all()
    closed = 0
    for cid in ids:
        with each_item(db, f"payments stale {cid}"):
            if reconcile_one(db, cid, now) in ("open", "skipped"):
                closed += db.execute(update(Checkout).where(Checkout.id == cid, Checkout.status == "pending")
                                     .values(status="expired").execution_options(synchronize_session="fetch")).rowcount
    return {"closed_stale": closed} if closed else {}
