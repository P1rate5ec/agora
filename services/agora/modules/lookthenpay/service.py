"""Look, Then Pay purchases: ask -> the seller hands over key and encrypted file (+ escrow deal) -> the buyer pays ->
the claims are checked in the sealed room -> atomic exchange, or refund. Endings that are not an exchange: endings.py.

Atomicity:
- What is checked is what is delivered. The package is accepted only if it opens with the sealed key to exactly the
  listed SHA-256, the check runs on what that same package opens to, and the buyer downloads that same package.
- The key release (a seal approval, a DB write) and the payment release (escrow) run inside one SAVEPOINT, key first,
  payment last. If either fails, neither moves: the purchase is `exchange_failed` and can be retried (escrow calls are
  idempotent per milestone, so a retry never pays twice) or abandoned (refund + wipe).
- Nobody but this module can release the key: its seal belongs to, and is approved by, the purchase itself
  (`key_owner`), never a member, so neither side can unseal it (and trigger the payment) through another route.
Card rail only ("payment on acceptance").
"""
from __future__ import annotations

import base64
import binascii
import logging
from datetime import timedelta
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.notify import notify

from . import held, listings
from .checker import get_ground
from .listings import create as create_listing  # noqa: F401 - long-standing name used by api.py and tests
from .models import LtpListing, LtpPurchase

log = logging.getLogger("agora.lookthenpay")
OPEN = ("awaiting_deposit", "deposited", "exchange_failed")
PAID = ("funded", "in_progress")
MAX_OPEN_PER_BUYER = 20
STEP_DAYS = 14  # how long each side has for its next step
KEEP_DAYS = 30  # how long the buyer can download after the exchange


def _escrow() -> Any:
    from agora.modules.escrow import api
    return api


def _seal() -> Any:
    from agora.modules.seal import api
    return api


def key_owner(p: LtpPurchase) -> str:
    """Owner and only approver of the purchase's key seal. Not a user id, so no member can act on the seal."""
    return f"ltp:{p.id}"


def note(p: LtpPurchase, step: str) -> None:
    p.history = [*(p.history or []), {"at": utcnow().isoformat(), "step": step}][-50:]


def tell(db: Session, p: LtpPurchase, user_ids: list[str], kind: str, title: str) -> None:
    for uid in user_ids:
        notify(db, uid, f"lookthenpay.{kind}", title, "", {"purchase_id": p.id})


def emit(db: Session, p: LtpPurchase, fact: str, **extra: Any) -> None:
    events.publish(db, f"lookthenpay.{fact}", {"purchase_id": p.id, "listing_id": p.listing_id,
                                               "buyer_id": p.buyer_id, "seller_id": p.seller_id,
                                               "deal_id": p.deal_id, **extra})


def terms(db: Session, p: LtpPurchase) -> dict:
    """What the two agreed on. Purchases from before terms were kept fall back to the listing."""
    if p.terms:
        return p.terms
    row = db.get(LtpListing, p.listing_id)
    return listings.terms_of(row) if row else {"title": "", "descriptor": {}, "assertions": [], "artifact_sha256": "",
                                               "price_minor": 0, "currency": "USD"}


# --- reading -----------------------------------------------------------------------------------------
def get_purchase(db: Session, purchase_id: str, user_id: str | None = None) -> LtpPurchase:
    p = db.get(LtpPurchase, purchase_id)
    if p is None or (user_id is not None and user_id not in (p.buyer_id, p.seller_id)):
        raise NotFound("purchase not found")
    return p


def lock(db: Session, purchase_id: str, user_id: str | None = None, nowait: bool = False) -> LtpPurchase:
    """The purchase row, locked until the transaction ends, so two requests never act on the same step."""
    get_purchase(db, purchase_id, user_id)
    db.flush()
    q = select(LtpPurchase).where(LtpPurchase.id == purchase_id).with_for_update(nowait=nowait)
    try:
        return db.execute(q.execution_options(populate_existing=True)).scalar_one()
    except OperationalError as exc:
        raise Conflict("this purchase is being checked right now; look again in a minute") from exc


def _as(db: Session, purchase_id: str, user_id: str, role: str, why: str) -> LtpPurchase:
    p = lock(db, purchase_id, user_id)
    if getattr(p, f"{role}_id") != user_id:
        raise Forbidden(why)
    return p


def mine(db: Session, user_id: str, role: str = "", listing_id: str = "", cursor: int = 0,
         limit: int = 20) -> tuple[list[LtpPurchase], int | None]:
    who = {"buyer": LtpPurchase.buyer_id == user_id, "seller": LtpPurchase.seller_id == user_id}.get(
        role, or_(LtpPurchase.buyer_id == user_id, LtpPurchase.seller_id == user_id))
    q = select(LtpPurchase).where(who).order_by(LtpPurchase.created_at.desc(), LtpPurchase.id)
    if listing_id:
        q = q.where(LtpPurchase.listing_id == listing_id)
    rows = list(db.scalars(q.offset(cursor).limit(limit + 1)))
    return rows[:limit], cursor + limit if len(rows) > limit else None


# --- 1. ask ------------------------------------------------------------------------------------------
def start_purchase(db: Session, listing_id: str, buyer_id: str, revision: int | None = None) -> LtpPurchase:
    mod = listings.moderation()
    listing = db.scalars(select(LtpListing).where(LtpListing.id == listing_id).with_for_update()
                         .execution_options(populate_existing=True)).first()
    if listing is None or listing.state != "listed" or not mod.is_reachable(db, listing.seller_id):
        raise NotFound("listing not found")
    if buyer_id == listing.seller_id:
        raise BadRequest("you cannot buy your own listing")
    if mod.is_blocked(db, buyer_id, listing.seller_id):
        raise NotFound("listing not found")  # the same answer as a listing that is gone: a block is never announced
    # a second tap returns the purchase already open instead of opening (and announcing) another
    open_one = db.scalars(select(LtpPurchase).where(LtpPurchase.listing_id == listing.id,
                                                    LtpPurchase.buyer_id == buyer_id,
                                                    LtpPurchase.state.in_(OPEN))).first()
    if open_one is not None:
        return open_one
    if revision is not None and revision != (listing.revision or 1):
        raise Conflict("the seller has changed this listing since you opened it; look at it again first")
    n = db.scalar(select(func.count()).select_from(LtpPurchase).where(LtpPurchase.buyer_id == buyer_id,
                                                                      LtpPurchase.state.in_(OPEN)))
    if int(n or 0) >= MAX_OPEN_PER_BUYER:
        raise Conflict(f"you already have {MAX_OPEN_PER_BUYER} open purchases; finish or cancel one first")
    p = LtpPurchase(listing_id=listing.id, buyer_id=buyer_id, seller_id=listing.seller_id,
                    terms=listings.terms_of(listing), expires_at=utcnow() + timedelta(days=STEP_DAYS))
    note(p, "requested")
    db.add(p)
    db.flush()
    emit(db, p, "requested")
    tell(db, p, [p.seller_id], "requested", "Someone wants to buy your listing")
    return p


# --- 2. hand over ------------------------------------------------------------------------------------
def deposit(db: Session, purchase_id: str, seller_id: str, key_b64: str, ciphertext_location: str = "",
            arbiter_id: str | None = None) -> LtpPurchase:
    """Seal the key the file is encrypted with. Can be repeated with a new key until the file has been accepted.
    `ciphertext_location` is ignored: the buyer downloads the package Agora checked, not one from somewhere else."""
    p = _as(db, purchase_id, seller_id, "seller", "only the seller hands over the file")
    if p.state != "awaiting_deposit":
        return p
    _still_allowed(db, p)
    try:
        key = base64.b64decode(key_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise BadRequest("key must be base64") from exc
    if len(key) != held.KEY:
        raise BadRequest(f"key must be {held.KEY} bytes (AES-256)")
    if arbiter_id in (p.buyer_id, p.seller_id):
        raise BadRequest("the arbiter cannot be the buyer or the seller")
    drop_key(db, p)
    owner = key_owner(p)
    seal = _seal().seal_payload(db, owner, key, "lookthenpay_key", {"purchase_id": p.id}, store_ciphertext=True,
                                release_policy={"type": "all_of", "approvers": [owner]})
    held.wipe(p.ground_session_id)
    try:
        folder = held.open_dir()
    except held.HeldError as exc:
        raise Conflict(str(exc)) from exc
    p.key_seal_id, p.ground_session_id, p.arbiter_id = seal["seal_id"], folder, arbiter_id
    db.flush()
    return p


def _still_allowed(db: Session, p: LtpPurchase) -> None:
    if listings.moderation().is_blocked(db, p.buyer_id, p.seller_id):
        raise Forbidden("this purchase cannot go on; you can cancel it")


def _uploading(db: Session, purchase_id: str, seller_id: str) -> LtpPurchase:
    p = _as(db, purchase_id, seller_id, "seller", "only the seller places the file")
    if p.state != "awaiting_deposit":
        raise Conflict(f"purchase is {p.state}")
    if not p.key_seal_id or not p.ground_session_id:
        raise Conflict("hand over the key first")
    return p


def add_piece(db: Session, purchase_id: str, seller_id: str, offset: int, chunk: bytes) -> dict:
    p = _uploading(db, purchase_id, seller_id)
    if offset == 0:
        others = db.scalars(select(LtpPurchase.ground_session_id).where(
            LtpPurchase.seller_id == seller_id, LtpPurchase.id != p.id, LtpPurchase.wiped_at.is_(None),
            LtpPurchase.ground_session_id.is_not(None)))
        if held.held_bytes(others) > held.MAX_PER_SELLER * held.max_artifact_bytes():
            raise Conflict("you have too many files waiting; finish or cancel another sale first")
    try:
        return {"purchase_id": p.id, "received": held.append(str(p.ground_session_id), offset, chunk)}
    except held.HeldError as exc:
        raise Conflict(str(exc)) from exc


def key_of(db: Session, p: LtpPurchase) -> bytes:
    key = _seal().owner_payload(db, p.key_seal_id, key_owner(p)) if p.key_seal_id else None
    if key is None:
        raise Conflict("the key for this purchase is gone")
    return key


def finish_upload(db: Session, purchase_id: str, seller_id: str) -> LtpPurchase:
    """All pieces are here: prove the package, then open the deal."""
    p = _uploading(db, purchase_id, seller_id)
    sid = str(p.ground_session_id)
    if not held.received(sid) and p.package_sha256 and held.package_path(sid):
        return _open_deal(db, p)  # an earlier try stored the file, but the deal could not be opened then
    try:
        package = held.take_part(sid)
    except held.HeldError as exc:
        raise Conflict(str(exc)) from exc
    return _accept_package(db, p, package)


def place_artifact(db: Session, purchase_id: str, seller_id: str, data: bytes) -> dict:
    """The plain file in one request (small files, scripts): encrypted here with the sealed key before it is kept."""
    p = _uploading(db, purchase_id, seller_id)
    if len(data) > held.max_artifact_bytes():
        raise BadRequest("the file is too large")
    p = _accept_package(db, p, held.encrypt(key_of(db, p), data))
    return {**to_dict(db, p, seller_id), "purchase_id": p.id, "sha256": terms(db, p)["artifact_sha256"], "size": len(data)}


def _accept_package(db: Session, p: LtpPurchase, package: bytes) -> LtpPurchase:
    try:
        info = held.store(str(p.ground_session_id), key_of(db, p), package, terms(db, p)["artifact_sha256"])
    except held.HeldError as exc:
        raise BadRequest(str(exc)) from exc
    p.package_sha256, p.package_size = info["sha256"], info["size"]
    return _open_deal(db, p)


def _open_deal(db: Session, p: LtpPurchase) -> LtpPurchase:
    t, escrow = terms(db, p), _escrow()
    from .claims import with_text

    now = utcnow()
    card = {"deliverable": f"{t['title']} (sha256 {t['artifact_sha256']})",
            "check": {"kind": "look_then_pay", "assertions": with_text(t["assertions"])},
            "licence": {"terms": str((t["descriptor"] or {}).get("licence", ""))},
            # backstop: even if this module never runs again, escrow's own time-out returns the money
            "delivery_deadline": (now + timedelta(days=2 * STEP_DAYS + 1)).isoformat()}
    deal = escrow.create_deal(
        db, p.seller_id, p.seller_id, f"Look, Then Pay: {t['title']}"[:200],
        [{"amount_minor": t["price_minor"], "description": "Key and file, once every claim has passed",
          "condition": "seal_unsealed", "params": {"seal_id": p.key_seal_id}}],
        buyer_id=p.buyer_id, purpose="dataset", currency=t["currency"], card=card, arbiter_id=p.arbiter_id)
    escrow.propose(db, deal["id"], p.seller_id)
    escrow.sign(db, deal["id"], p.seller_id)
    p.deal_id, p.milestone_id, p.state = deal["id"], deal["milestones"][0]["id"], "deposited"
    p.expires_at = now + timedelta(days=STEP_DAYS)
    note(p, "deposited")
    db.flush()
    emit(db, p, "deposited")
    tell(db, p, [p.buyer_id], "deposited", "The file you asked for is ready to check and pay for")
    return p


# --- 3. pay ------------------------------------------------------------------------------------------
def fund(db: Session, purchase_id: str, buyer_id: str, client: str | None = None) -> dict:
    """Buyer signs the deal and starts card checkout (payment on acceptance). Paid once the processor confirms."""
    p = _as(db, purchase_id, buyer_id, "buyer", "only the buyer pays")
    if p.state != "deposited":
        raise Conflict(f"purchase is {p.state}")
    _still_allowed(db, p)
    escrow = _escrow()
    escrow.sign(db, p.deal_id, buyer_id)
    return escrow.fund(db, p.deal_id, buyer_id, idem_key=f"ltp:{p.id}", client=client)


def deal_view(db: Session, p: LtpPurchase) -> tuple[str, str]:
    """(deal state, milestone state)."""
    st = _escrow().deal_status(db, p.deal_id)
    ms = next((m for m in st["milestones"] if m["id"] == p.milestone_id), {"state": "pending"})
    return st["state"], ms["state"]


# --- 4. check and exchange ---------------------------------------------------------------------------
def run_check(db: Session, purchase_id: str, user_id: str | None) -> LtpPurchase:
    """Check the claims on what the held package opens to, then exchange (pass) or refund and wipe (fail)."""
    p = lock(db, purchase_id, user_id, nowait=True)
    if p.state in ("exchanged", "refunded"):
        return p
    if p.state == "exchange_failed":
        return _exchange(db, p)
    if p.state != "deposited" or deal_view(db, p)[0] not in PAID:
        raise Conflict("the buyer's payment must be confirmed before the check runs")
    t, sid = terms(db, p), str(p.ground_session_id)
    try:
        raw = get_ground().check(sid, held.open_package(sid, key_of(db, p), t["artifact_sha256"]), t["assertions"], db)
    except held.HeldError as exc:
        raise Conflict(str(exc)) from exc
    except HTTPException:  # operator kill switch (503)
        raise
    except Exception as exc:  # the room could not run: nothing is decided, nothing moves
        log.error("lookthenpay check could not run for %s: %s", p.id, type(exc).__name__)
        raise Conflict("the check could not run right now; nothing was paid or handed over. Try again later") from exc
    p.results = {a["id"]: raw.get(a["id"]) is True for a in t["assertions"]}  # pass/fail only
    passed = bool(p.results) and all(p.results.values())
    note(p, "check_passed" if passed else "check_failed")
    if not passed:
        from .endings import refund

        return refund(db, p, "check_failed")
    escrow = _escrow()
    if deal_view(db, p)[1] == "pending":
        escrow.deliver(db, p.deal_id, p.milestone_id, p.seller_id, [t["artifact_sha256"]], p.key_seal_id,
                       "checked in the sealed room")
    return _exchange(db, p)


def _exchange(db: Session, p: LtpPurchase) -> LtpPurchase:
    seal, escrow = _seal(), _escrow()
    sp = db.begin_nested()
    try:
        seal.approve_release(db, p.key_seal_id, key_owner(p))  # 1. key (DB only: rolled back on failure)
        if not seal.is_released(db, p.key_seal_id):
            raise RuntimeError("key seal did not release")
        escrow.release_on_check(db, p.deal_id, p.milestone_id, None)  # 2. money (idempotent per milestone)
        if deal_view(db, p)[1] not in ("released", "releasing"):  # releasing = payout queued after commit
            raise RuntimeError("payment not released")
        sp.commit()
    except Exception as exc:  # noqa: BLE001 - compensate: neither side moves
        sp.rollback()
        log.warning("lookthenpay exchange failed for %s: %s", p.id, type(exc).__name__)
        if p.state != "exchange_failed":  # a retry that fails again is not news
            note(p, "exchange_failed")
            emit(db, p, "exchange_failed")
            tell(db, p, [p.buyer_id, p.seller_id], "exchange_failed",
                 "The claims passed, but the payment could not be released yet")
            p.expires_at = utcnow() + timedelta(days=STEP_DAYS)
        p.state, p.error = "exchange_failed", "payment not released"
        db.flush()
        return p
    return exchanged(db, p)


def exchanged(db: Session, p: LtpPurchase) -> LtpPurchase:
    p.state, p.error = "exchanged", None
    p.expires_at = utcnow() + timedelta(days=KEEP_DAYS)
    note(p, "exchanged")
    db.flush()
    emit(db, p, "exchanged")
    tell(db, p, [p.buyer_id], "exchanged", "Every claim passed: your file is ready to download")
    tell(db, p, [p.seller_id], "sold", "Every claim passed: your payment is on its way")
    return p


# --- 5. take delivery --------------------------------------------------------------------------------
def key_for_buyer(db: Session, purchase_id: str, buyer_id: str) -> bytes:
    p = get_purchase(db, purchase_id, buyer_id)
    if p.buyer_id != buyer_id or p.state != "exchanged":
        raise NotFound("no key available")
    key = _seal().release_payload(db, p.key_seal_id)
    if key is None:
        raise Conflict("this file is no longer available for download" if p.wiped_at else "key not released")
    return key


def package_for_buyer(db: Session, purchase_id: str, buyer_id: str) -> Any:
    """Path of the encrypted file, for the buyer once exchanged."""
    p = get_purchase(db, purchase_id, buyer_id)
    if p.buyer_id != buyer_id or p.state != "exchanged":
        raise NotFound("no file available")
    path = held.package_path(p.ground_session_id)
    if path is None:
        raise Conflict("this file is no longer available for download")
    return path


def mark_received(db: Session, purchase_id: str, buyer_id: str) -> LtpPurchase:
    p = _as(db, purchase_id, buyer_id, "buyer", "only the buyer receives the file")
    if p.state != "exchanged":
        raise Conflict("there is nothing to receive yet")
    if not any(h["step"] == "downloaded" for h in p.history or []):
        note(p, "downloaded")
        db.flush()
    return p


def drop_key(db: Session, p: LtpPurchase) -> None:
    if p.key_seal_id:
        _seal().delete_user_data(db, key_owner(p))  # the seal's stored key is erased; its hash entry stays


from .endings import abandon, delete_user_data  # noqa: F401 - long-standing names used by api.py and tests
from .views import to_dict
