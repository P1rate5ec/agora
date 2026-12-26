"""Listings: create, browse, edit, withdraw, list again, delete."""
from __future__ import annotations

import logging
import re
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import BadRequest, Conflict, NotFound

from . import claims, held
from .models import LtpListing, LtpPurchase

log = logging.getLogger("agora.lookthenpay")
HEX64 = re.compile(r"^[0-9a-f]{64}$")
MAX_ACTIVE = 50
KINDS = ("dataset", "model", "code", "document", "other")
DESCRIPTOR = {"description": 4000, "kind": 24, "licence": 2000, "file_name": 200, "format": 40}


def moderation() -> Any:
    try:
        from agora.modules.moderation import api
    except ImportError as exc:  # the block and content checks cannot run: refuse rather than skip them
        raise HTTPException(status_code=503, detail="the safety check is unavailable; try again later") from exc
    return api


def limits() -> tuple[list[str], int]:
    """The currencies and the most a deal can cost: a listing outside them could never be paid for, so it is refused
    when it is written instead of after a buyer has waited."""
    from agora.modules.escrow import api as escrow

    out = escrow.card_limits()
    return out["currencies"], out["max_deal_minor"]


def _descriptor(raw: dict | None) -> dict:
    raw = raw or {}
    unknown = set(raw) - set(DESCRIPTOR) - {"file_size"}
    if unknown:
        raise BadRequest(f"unknown listing detail: {min(str(u) for u in unknown)[:40]}")
    out: dict[str, Any] = {}
    for key, limit in DESCRIPTOR.items():
        v = raw.get(key)
        if v in (None, ""):
            continue
        if not isinstance(v, str) or len(v) > limit:
            raise BadRequest(f"{key} must be text of at most {limit} characters")
        out[key] = v.strip()
    size = raw.get("file_size")
    if size is not None:
        if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
            raise BadRequest("file_size must be a positive whole number")
        if size > held.max_artifact_bytes():
            raise BadRequest(f"the file is larger than {held.max_artifact_bytes() // (1024 * 1024)} MB")
        out["file_size"] = size
    if out.get("kind") and out["kind"] not in KINDS:
        raise BadRequest("kind must be one of: " + ", ".join(KINDS))
    return out


def _fill(row: LtpListing, title: str, descriptor: dict | None, assertions: list[dict], artifact_sha256: str,
          price_minor: int, currency: str) -> None:
    sha = (artifact_sha256 or "").lower()
    if not HEX64.match(sha):
        raise BadRequest("artifact_sha256 must be a SHA-256 hex digest")
    currencies, most = limits()
    if not 0 < price_minor <= most:
        raise BadRequest(f"the price must be above zero and at most {most // 100:,}.00")
    if currency.upper() not in currencies:
        raise BadRequest("the currency must be one of: " + ", ".join(currencies))
    if not title.strip():
        raise BadRequest("a title is required")
    clean = _descriptor(descriptor)
    checked = claims.normalize(assertions)
    for a in checked:
        if a["kind"] == "sha256_equals" and a["params"]["sha256"] != sha:
            raise BadRequest("the checksum claim is not the checksum of the listed file, so it could never pass")
    text = "\n".join([title, clean.get("description", ""), clean.get("licence", ""), clean.get("file_name", "")])
    ok, _ = moderation().check_text(text)
    if not ok:
        raise BadRequest("this text was refused by the content filter; please reword it")
    row.title, row.descriptor, row.assertions = title.strip()[:200], clean, checked
    row.artifact_sha256, row.price_minor, row.currency = sha, int(price_minor), currency.upper()
    row.search_text = f"{row.title}\n{clean.get('description', '')}".lower()


def create(db: Session, seller_id: str, title: str, descriptor: dict, assertions: list[dict], artifact_sha256: str,
           price_minor: int, currency: str = "USD") -> LtpListing:
    row = LtpListing(seller_id=seller_id)
    _fill(row, title, descriptor, assertions, artifact_sha256, price_minor, currency)
    active = db.scalar(select(func.count()).select_from(LtpListing).where(LtpListing.seller_id == seller_id,
                                                                          LtpListing.state == "listed"))
    if int(active or 0) >= MAX_ACTIVE:
        raise Conflict(f"you can have at most {MAX_ACTIVE} listings at a time")
    db.add(row)
    db.flush()
    events.publish(db, "lookthenpay.listed", {"listing_id": row.id, "seller_id": seller_id})
    return row


def visible(db: Session, listing_id: str, viewer_id: str) -> LtpListing:
    """The seller always; anyone else while it is listed, unless blocked either way or the seller is gone."""
    row = db.get(LtpListing, listing_id)
    if row is None or (row.seller_id != viewer_id and (
            row.state != "listed" or moderation().is_blocked(db, row.seller_id, viewer_id)
            or not moderation().is_reachable(db, row.seller_id))):
        raise NotFound("listing not found")
    return row


def owned(db: Session, listing_id: str, user_id: str, lock: bool = False) -> LtpListing:
    q = select(LtpListing).where(LtpListing.id == listing_id, LtpListing.seller_id == user_id)
    row = db.scalars(q.with_for_update().execution_options(populate_existing=True) if lock else q).first()
    if row is None:
        raise NotFound("listing not found")
    return row


def browse(db: Session, viewer_id: str, q: str = "", kind: str = "", mine: bool = False, sort: str = "new",
           cursor: int = 0, limit: int = 20) -> dict:
    stmt = select(LtpListing)
    if mine:
        stmt = stmt.where(LtpListing.seller_id == viewer_id)
    else:
        from agora.core.models import User

        hidden = moderation().blocked_ids(db, viewer_id)
        stmt = stmt.where(LtpListing.state == "listed",
                          LtpListing.seller_id.in_(select(User.id).where(User.status == "active")))
        if hidden:
            stmt = stmt.where(LtpListing.seller_id.not_in(hidden))
    for word in q.lower().split()[:8]:
        stmt = stmt.where(LtpListing.search_text.contains(word, autoescape=True))
    order = {"price_low": LtpListing.price_minor.asc(), "price_high": LtpListing.price_minor.desc()}.get(sort)
    stmt = stmt.order_by(*([order] if order is not None else []), LtpListing.created_at.desc(), LtpListing.id)
    rows: list[LtpListing] = []
    at, more = cursor, False
    # `kind` lives in JSON and reachability in another module: filter while reading, so pages stay full
    while True:
        batch = list(db.scalars(stmt.offset(at).limit(100)))
        ok = {r.seller_id for r in batch} if mine else moderation().reachable_ids(db, {r.seller_id for r in batch})
        for r in batch:
            if r.seller_id in ok and (not kind or (r.descriptor or {}).get("kind", "dataset") == kind):
                if len(rows) == limit:
                    more = True
                    break
                rows.append(r)
            at += 1
        if more or len(batch) < 100:
            break
    return {"items": [to_dict(r, viewer_id) for r in rows], "next_cursor": at if more else None}


def edit(db: Session, listing_id: str, user_id: str, changes: dict[str, Any]) -> LtpListing:
    """Purchases already open keep the terms the buyer saw (LtpPurchase.terms)."""
    row = owned(db, listing_id, user_id, lock=True)
    kept = {k: v for k, v in (row.descriptor or {}).items() if k in DESCRIPTOR or k == "file_size"}
    new = {"title": row.title, "descriptor": kept, "assertions": row.assertions,
           "artifact_sha256": row.artifact_sha256, "price_minor": row.price_minor, "currency": row.currency, **changes}
    _fill(row, **new)
    row.revision = (row.revision or 1) + 1
    db.flush()
    return row


def relist(db: Session, listing_id: str, user_id: str) -> LtpListing:
    row = owned(db, listing_id, user_id, lock=True)
    row.state = "listed"
    db.flush()
    return row


def delete(db: Session, listing_id: str, user_id: str) -> None:
    row = owned(db, listing_id, user_id, lock=True)
    if db.scalar(select(LtpPurchase.id).where(LtpPurchase.listing_id == row.id).limit(1)):
        raise Conflict("someone has already asked to buy this, so its record stays; withdraw the listing instead")
    db.delete(row)
    db.flush()


def terms_of(row: LtpListing) -> dict:
    return {"title": row.title, "descriptor": row.descriptor or {}, "assertions": row.assertions or [],
            "artifact_sha256": row.artifact_sha256, "price_minor": row.price_minor, "currency": row.currency}


def to_dict(row: LtpListing, viewer_id: str | None = None) -> dict:
    out = {"id": row.id, "seller_id": row.seller_id, "title": row.title, "descriptor": row.descriptor or {},
           "assertions": claims.with_text(row.assertions), "artifact_sha256": row.artifact_sha256,
           "price_minor": row.price_minor, "currency": row.currency, "state": row.state,
           "revision": row.revision or 1, "created_at": row.created_at.isoformat() if row.created_at else None}
    return out if viewer_id is None else {**out, "mine": row.seller_id == viewer_id}
