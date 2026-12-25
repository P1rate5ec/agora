"""Every way a purchase ends without an exchange, and the clean-up after every ending: walking away, refunds, time-outs,
money that moved on the Deal Card itself, account deletion, and removing held files and unused keys."""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from agora.core.errors import Conflict
from agora.core.ids import utcnow

from . import held
from .checker import get_ground
from .models import LtpListing, LtpPurchase

log = logging.getLogger("agora.lookthenpay")
ENDED = ("refunded", "cancelled", "expired")
REMIND_DAYS = 5
LATE_PAYMENT_DAYS = 60  # how long an ended purchase's deal is still watched for a checkout that finished late


def _s() -> Any:
    from . import service

    return service


def _aware(dt: datetime | None) -> datetime | None:
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=UTC)


# --- clean-up ----------------------------------------------------------------------------------------
def clean(db: Session, p: LtpPurchase) -> None:
    """Remove the held file and the stored key. A failure is remembered and tried again by `sweep`."""
    try:
        if p.ground_session_id:
            get_ground().wipe(p.ground_session_id)
        done = held.wipe(p.ground_session_id)
        _s().drop_key(db, p)
    except Exception as exc:  # noqa: BLE001 - the refund must stand even when the disk does not answer
        log.error("lookthenpay clean-up failed for %s: %s", p.id, type(exc).__name__)
        done = False
    p.wiped_at = utcnow() if done else None
    p.error = None if done else "wipe pending"
    db.flush()


def _end(db: Session, p: LtpPurchase, state: str, step: str) -> LtpPurchase:
    p.state, p.expires_at = state, None
    _s().note(p, step)
    clean(db, p)
    return p


# --- endings -----------------------------------------------------------------------------------------
def refund(db: Session, p: LtpPurchase, reason: str) -> LtpPurchase:
    """The buyer gets the payment back in full; file and key are removed. `reason`: a short code for the history."""
    s = _s()
    s._escrow().refund_milestone(db, p.deal_id, p.milestone_id, reason=f"ltp_{reason}")
    _end(db, p, "refunded", reason if reason != "check_failed" else "refunded")
    s.emit(db, p, "refunded", reason=reason)
    why = {"check_failed": "A claim did not pass: the buyer is refunded",
           "expired": "Time ran out: the buyer is refunded"}.get(reason, "This purchase was stopped: the buyer is refunded")
    s.tell(db, p, [p.buyer_id, p.seller_id], "refunded", why)
    return p


def close_unpaid(db: Session, p: LtpPurchase, state: str, by: str | None = None) -> LtpPurchase:
    """`cancelled` (someone walked away) or `expired`, before any payment."""
    s = _s()
    _end(db, p, state, state)  # first, so escrow's own event finds this purchase already ended
    if p.deal_id:
        try:
            with db.begin_nested():
                s._escrow().cancel(db, p.deal_id, by if by in (p.buyer_id, p.seller_id) else None)
        except Exception as exc:  # noqa: BLE001 - `late_payment` covers a deal that stays open
            log.warning("could not cancel the deal of %s: %s", p.id, type(exc).__name__)
    s.emit(db, p, state)
    s.tell(db, p, [u for u in (p.buyer_id, p.seller_id) if u != by], state,
           "A purchase was cancelled before payment" if state == "cancelled" else "A purchase ran out of time")
    return p


def cancel_waiting(db: Session, listing_id: str, seller_id: str) -> None:
    """The listing is withdrawn: purchases for which no file was handed over yet end; the others go on."""
    s = _s()
    for pid in list(db.scalars(select(LtpPurchase.id).where(LtpPurchase.listing_id == listing_id,
                                                            LtpPurchase.state == "awaiting_deposit"))):
        p = s.lock(db, pid)
        if p.state == "awaiting_deposit":
            close_unpaid(db, p, "cancelled", by=seller_id)


def abandon(db: Session, purchase_id: str, user_id: str) -> LtpPurchase:
    """Either side stops. Nothing paid: cancelled. Paid but not exchanged: refunded in full."""
    s = _s()
    p = settle(db, s.lock(db, purchase_id, user_id, nowait=True))
    if p.state not in s.OPEN:
        raise Conflict("this purchase has already ended")
    if p.deal_id and s.deal_view(db, p)[0] in s.PAID:
        return refund(db, p, "stopped")
    if p.deal_id and s.deal_view(db, p)[0] == "disputed":
        raise Conflict("the deal is in dispute; it ends when the dispute is decided")
    return close_unpaid(db, p, "cancelled", by=user_id)


# --- following the Deal Card -------------------------------------------------------------------------
def settle(db: Session, p: LtpPurchase) -> LtpPurchase:
    """Bring the purchase in line with its deal: payment confirmed, or the money decided on the Deal Card itself (a
    dispute, a time-out, a cancelled deal). Safe to call at any time on a locked purchase."""
    s = _s()
    if not p.deal_id:
        return p
    if p.state in ("cancelled", "expired"):
        deal, ms = s.deal_view(db, p)
        if deal in s.PAID and ms in ("pending", "delivered"):  # the checkout finished after the purchase had ended
            s._escrow().refund_milestone(db, p.deal_id, p.milestone_id, reason="ltp_late_payment")
            s.note(p, "late_payment_refunded")
            s.tell(db, p, [p.buyer_id], "refunded", "Your payment came after the purchase had ended: it is refunded")
            db.flush()
        return p
    if p.state not in ("deposited", "exchange_failed"):
        return p
    deal, ms = s.deal_view(db, p)
    if deal == "cancelled":
        _end(db, p, "cancelled", "cancelled")
        s.tell(db, p, [p.buyer_id, p.seller_id], "cancelled", "A purchase was cancelled before payment")
    elif ms == "refunded":
        _end(db, p, "refunded", "refunded")
        s.emit(db, p, "refunded", reason="deal")
        s.tell(db, p, [p.buyer_id, p.seller_id], "refunded", "This purchase was stopped: the buyer is refunded")
    elif ms in ("released", "releasing", "split"):  # the seller was paid (an arbiter decided so): the buyer gets the file
        s._seal().approve_release(db, p.key_seal_id, s.key_owner(p))
        s.exchanged(db, p)
    elif deal in s.PAID and p.funded_at is None:
        p.funded_at = utcnow()
        p.expires_at = p.funded_at + timedelta(days=s.STEP_DAYS)
        s.note(p, "funded")
        db.flush()
        s.tell(db, p, [p.buyer_id], "funded", "Your payment is confirmed: the claims can be checked now")
    return p


def viewed(db: Session, purchase_id: str, user_id: str) -> LtpPurchase:
    """For the purchase screen: up to date with the deal, without waiting for a running check."""
    s = _s()
    p = s.get_purchase(db, purchase_id, user_id)
    if not p.deal_id or p.state in ("exchanged", "refunded"):
        return p
    try:
        with db.begin_nested():
            settle(db, s.lock(db, purchase_id, user_id, nowait=True))
    except Exception as exc:  # noqa: BLE001 - reading must work while a check holds the row
        log.info("purchase %s not settled on view: %s", purchase_id, type(exc).__name__)
    db.refresh(p)
    return p


# --- time-outs (worker job) --------------------------------------------------------------------------
def _due(db: Session, p: LtpPurchase, now: datetime) -> None:
    s = _s()
    p = settle(db, s.lock(db, p.id, nowait=True))
    if p.state in s.OPEN:
        if p.expires_at is None:
            p.expires_at = now + timedelta(days=s.STEP_DAYS)
        elif _aware(p.expires_at) <= now:  # type: ignore[operator]
            deal = s.deal_view(db, p)[0] if p.deal_id else ""
            if deal in s.PAID:
                refund(db, p, "expired")
            elif deal != "disputed":
                close_unpaid(db, p, "expired")
    elif p.state == "exchanged" and p.wiped_at is None and p.expires_at is not None:
        left = _aware(p.expires_at) - now  # type: ignore[operator]
        steps = {h["step"] for h in p.history or []}
        if left <= timedelta(0):
            clean(db, p)
        elif left <= timedelta(days=REMIND_DAYS) and not steps & {"downloaded", "reminded"}:
            s.note(p, "reminded")
            s.tell(db, p, [p.buyer_id], "reminder", "Download your file soon: it is removed in a few days")
    elif p.state in ENDED and p.wiped_at is None:
        clean(db, p)
    db.flush()


def sweep(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Job: time-outs, late payments, retries of failed clean-ups, and folders no purchase owns."""
    from agora.jobs import each_item

    now = _aware(now) or utcnow()
    P = LtpPurchase
    ids = list(db.scalars(select(P.id).where(or_(
        P.state.in_(_s().OPEN),
        (P.state == "exchanged") & P.wiped_at.is_(None),
        P.state.in_(ENDED) & P.wiped_at.is_(None),
        P.state.in_(("cancelled", "expired")) & P.deal_id.is_not(None)
        & (P.created_at > now - timedelta(days=LATE_PAYMENT_DAYS)))).order_by(P.expires_at)))
    for pid in ids:
        with each_item(db, "lookthenpay purchase"):
            p = db.get(P, pid)
            if p is not None:
                _due(db, p, now)
    live = set(db.scalars(select(P.ground_session_id).where(P.wiped_at.is_(None), P.ground_session_id.is_not(None))))
    return {"purchases": len(ids), "folders": held.sweep(live)}


def purge_held(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Job: removes files and keys whose time is over, and nothing else. It never reads or moves money, tells nobody and
    needs no other feature, so it is safe to run while this feature is switched off. Purchases that have a deal and are
    still open wait for `sweep`; so does a paid file its buyer has not downloaded, because they cannot fetch it now."""
    from agora.jobs import each_item

    now, s, P, n = _aware(now) or utcnow(), _s(), LtpPurchase, 0
    over = P.expires_at.is_not(None) & (P.expires_at <= now)
    ids = list(db.scalars(select(P.id).where(P.wiped_at.is_(None), or_(
        P.state.in_(ENDED), (P.state == "exchanged") & over, P.state.in_(s.OPEN) & P.deal_id.is_(None) & over))))
    for pid in ids:
        with each_item(db, "lookthenpay held file"):
            p = s.lock(db, pid, nowait=True)
            if p.state in s.OPEN and p.deal_id is None:
                _end(db, p, "expired", "expired")
            elif p.state in ENDED or (p.state == "exchanged" and "downloaded" in {h["step"] for h in p.history or []}):
                clean(db, p)
            n += int(p.wiped_at is not None)
    live = set(db.scalars(select(P.ground_session_id).where(P.wiped_at.is_(None), P.ground_session_id.is_not(None))))
    return {"purchases": n, "folders": held.sweep(live)}


# --- account deletion --------------------------------------------------------------------------------
def delete_user_data(db: Session, user_id: str) -> None:
    """Open purchases end (refunded if paid), the member's listings are blanked. A file somebody else already paid for
    stays available to them until its normal end; the member's own downloads are removed at once."""
    s = _s()
    for row in db.scalars(select(LtpListing).where(LtpListing.seller_id == user_id)):
        row.state, row.descriptor, row.title, row.search_text = "withdrawn", {}, "[deleted]", ""
    for pid in list(db.scalars(select(LtpPurchase.id).where(or_(LtpPurchase.buyer_id == user_id,
                                                                LtpPurchase.seller_id == user_id)))):
        p = settle(db, s.lock(db, pid))
        if p.state in s.OPEN:
            if p.deal_id and s.deal_view(db, p)[0] in s.PAID:
                refund(db, p, "stopped")
            else:
                close_unpaid(db, p, "cancelled", by=user_id)
        elif p.state == "exchanged" and p.buyer_id == user_id:
            clean(db, p)
        p.ciphertext_location = None
        if p.seller_id == user_id and p.terms:
            p.terms = {**p.terms, "descriptor": {k: v for k, v in (p.terms.get("descriptor") or {}).items()
                                                 if k in ("licence", "kind", "format")}}
    db.flush()


def export_user_data(db: Session, user_id: str) -> dict:
    from .listings import to_dict as listing_dict
    from .views import to_dict

    rows = db.scalars(select(LtpListing).where(LtpListing.seller_id == user_id).order_by(LtpListing.created_at))
    bought = db.scalars(select(LtpPurchase).where(or_(LtpPurchase.buyer_id == user_id, LtpPurchase.seller_id == user_id))
                        .order_by(LtpPurchase.created_at))
    return {"listings": [listing_dict(r) for r in rows], "purchases": [to_dict(db, p, user_id) for p in bought]}
