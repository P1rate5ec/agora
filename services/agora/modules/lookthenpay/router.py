"""Look, Then Pay routes (flag AGORA_FLAG_LOOKTHENPAY, off by default: needs payments-lawyer + Stripe review)."""
from __future__ import annotations

import base64
import os
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_human
from agora.core.config import get_settings
from agora.core.db import get_db
from agora.fieldlimits import CODE, HASH, ID, ITEMS, LINE, TEXT
from agora.modules.account.api import AdultHuman
from agora.modules.escrow import api as escrow

from . import claims, endings, listings, service


def _enabled() -> None:
    if os.environ.get("AGORA_FLAG_LOOKTHENPAY", "0") != "1":
        raise HTTPException(status_code=404, detail="feature not enabled")


router = APIRouter(prefix="/lookthenpay", tags=["lookthenpay"], dependencies=[Depends(_enabled)])
Human = Annotated[Principal, Depends(require_human)]
Anyone = Annotated[Principal, Depends(get_principal)]
DB = Annotated[Session, Depends(get_db)]
Cursor = Annotated[int, Query(ge=0, le=100_000)]
Limit = Annotated[int, Query(ge=1, le=50)]
NOTICE = ("Agora never holds the money (card: payment on acceptance at the processor). The file is kept encrypted and "
          "opened only to check it; the check reports pass or fail per claim and nothing else. A passed check is not a "
          "warranty of rights or of anything the claims do not say.")


class ListingIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    descriptor: dict = Field(default_factory=dict)
    assertions: list[dict] = Field(min_length=1, max_length=ITEMS)
    artifact_sha256: str = Field(max_length=HASH)
    price_minor: int = Field(gt=0)
    currency: str = Field("USD", max_length=CODE)


class ListingPatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    descriptor: dict | None = None
    assertions: list[dict] | None = Field(None, min_length=1, max_length=ITEMS)
    artifact_sha256: str | None = Field(None, max_length=HASH)
    price_minor: int | None = Field(None, gt=0)
    currency: str | None = Field(None, max_length=CODE)


class PurchaseIn(BaseModel):
    revision: int | None = None  # of the listing the buyer is looking at


class DepositIn(BaseModel):
    key_b64: str = Field(max_length=HASH)
    ciphertext_location: str = Field("", max_length=TEXT)  # ignored: see service.deposit
    arbiter_id: str | None = Field(None, max_length=ID)


class ReportIn(BaseModel):
    reason: str = Field(max_length=CODE)
    details: str = Field("", max_length=LINE)


# --- listings ----------------------------------------------------------------------------------------
@router.get("/claims")
def claim_catalogue(p: Anyone) -> dict:
    """The claims a listing can make, with what each needs."""
    currencies, most = listings.limits()
    return {**claims.catalogue(), "kinds": list(listings.KINDS), "currencies": currencies, "max_price_minor": most,
            "notice": NOTICE}


@router.post("/listings")
def create_listing(body: ListingIn, p: AdultHuman, db: DB) -> dict:
    row = listings.create(db, p.user_id, body.title, body.descriptor, body.assertions, body.artifact_sha256,
                          body.price_minor, body.currency)
    return {**listings.to_dict(row, p.user_id), "notice": NOTICE}


@router.get("/listings")
def browse(p: Anyone, db: DB, q: Annotated[str, Query(max_length=200)] = "",
           kind: Annotated[str, Query(max_length=24)] = "", mine: bool = False,
           sort: Literal["new", "price_low", "price_high"] = "new", cursor: Cursor = 0, limit: Limit = 20) -> dict:
    return {**listings.browse(db, p.user_id, q, kind, mine, sort, cursor, limit), "notice": NOTICE}


@router.get("/listings/{listing_id}")
def get_listing(listing_id: str, p: Anyone, db: DB) -> dict:
    row = listings.visible(db, listing_id, p.user_id)
    open_one = next((x for x in service.mine(db, p.user_id, "buyer", listing_id, 0, 50)[0]
                     if x.state in service.OPEN), None)
    return {**listings.to_dict(row, p.user_id), "my_purchase_id": open_one.id if open_one else None, "notice": NOTICE}


@router.patch("/listings/{listing_id}")
def edit_listing(listing_id: str, body: ListingPatch, p: AdultHuman, db: DB) -> dict:
    """Seller only. Purchases already open keep the terms the buyer saw."""
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    return listings.to_dict(listings.edit(db, listing_id, p.user_id, changes), p.user_id)


@router.post("/listings/{listing_id}/withdraw")
def withdraw(listing_id: str, p: Human, db: DB) -> dict:
    """Hidden from new buyers; buyers still waiting for the file are told it is cancelled."""
    row = listings.owned(db, listing_id, p.user_id, lock=True)
    if row.state == "listed":
        row.state = "withdrawn"
        endings.cancel_waiting(db, row.id, p.user_id)
    return listings.to_dict(row, p.user_id)


@router.post("/listings/{listing_id}/relist")
def relist(listing_id: str, p: AdultHuman, db: DB) -> dict:
    return listings.to_dict(listings.relist(db, listing_id, p.user_id), p.user_id)


@router.delete("/listings/{listing_id}")
def delete_listing(listing_id: str, p: Human, db: DB) -> dict:
    listings.delete(db, listing_id, p.user_id)
    return {"deleted": True}


@router.post("/listings/{listing_id}/report")
def report_listing(listing_id: str, body: ReportIn, p: Human, db: DB) -> dict:
    row = listings.visible(db, listing_id, p.user_id)
    if row.seller_id == p.user_id:
        raise HTTPException(status_code=400, detail="you cannot report your own listing")
    rid = listings.moderation().report(db, p.user_id, "other", f"lookthenpay:{row.id}", body.reason,
                                       f"[Look Then Pay listing by {row.seller_id}] {body.details}")
    return {"report_id": rid}


@router.post("/listings/{listing_id}/purchase")
def purchase(listing_id: str, p: AdultHuman, db: DB, body: PurchaseIn | None = None) -> dict:
    row = service.start_purchase(db, listing_id, p.user_id, body.revision if body else None)
    return {**service.to_dict(db, row, p.user_id), "notice": NOTICE}


# --- purchases ---------------------------------------------------------------------------------------
@router.get("/purchases")
def my_purchases(p: Anyone, db: DB, role: Literal["", "buyer", "seller"] = "",
                 listing_id: Annotated[str, Query(max_length=ID)] = "", cursor: Cursor = 0, limit: Limit = 20) -> dict:
    rows, more = service.mine(db, p.user_id, role, listing_id, cursor, limit)
    return {"items": [service.to_dict(db, x, p.user_id) for x in rows], "next_cursor": more}


@router.get("/purchases/{purchase_id}")
def get_purchase(purchase_id: str, p: Anyone, db: DB) -> dict:
    out = service.to_dict(db, endings.viewed(db, purchase_id, p.user_id), p.user_id)
    if "upload" in out:
        out["upload"]["chunk_bytes"] = chunk_bytes()
    return {**out, "notice": NOTICE}


@router.post("/purchases/{purchase_id}/deposit")
def deposit(purchase_id: str, body: DepositIn, p: AdultHuman, db: DB) -> dict:
    """Seller: hand over the key (32 bytes, base64) the file is encrypted with, then upload the file."""
    row = service.deposit(db, purchase_id, p.user_id, body.key_b64, body.ciphertext_location, body.arbiter_id)
    out = service.to_dict(db, row, p.user_id)
    if "upload" in out:
        out["upload"]["chunk_bytes"] = chunk_bytes()
    return out


def chunk_bytes() -> int:
    """How large one piece of an upload may be on this server (its request-size limit, minus a margin)."""
    limit = get_settings().max_body_bytes
    return min(limit, 8 * 1024 * 1024) - 16_384 if limit > 32_768 else 8 * 1024 * 1024


@router.post("/purchases/{purchase_id}/file")
async def upload_piece(purchase_id: str, request: Request, p: AdultHuman, db: DB,
                       offset: Annotated[int, Query(ge=0)] = 0) -> dict:
    """Seller: raw body = the next piece of the encrypted file (nonce + AES-256-GCM output), at `offset`."""
    data = await request.body()
    return await run_in_threadpool(service.add_piece, db, purchase_id, p.user_id, offset, data)


@router.post("/purchases/{purchase_id}/file/finish")
def finish_upload(purchase_id: str, p: AdultHuman, db: DB) -> dict:
    """Seller: every piece is there. Proves the file and opens the deal for the buyer."""
    return service.to_dict(db, service.finish_upload(db, purchase_id, p.user_id), p.user_id)


@router.post("/purchases/{purchase_id}/artifact")
async def place_artifact(purchase_id: str, request: Request, p: AdultHuman, db: DB) -> dict:
    """Seller: the plain file in one request (must hash to the listed checksum); encrypted before it is kept."""
    data = await request.body()
    return await run_in_threadpool(service.place_artifact, db, purchase_id, p.user_id, data)


@router.post("/purchases/{purchase_id}/fund")
def fund(purchase_id: str, p: AdultHuman, db: DB, x_agora_client: Annotated[str | None, Header()] = None,
         user_agent: Annotated[str | None, Header(include_in_schema=False)] = None) -> dict:
    """Buyer: sign and pay on the website. Asked again while the payment is open, it answers with the same page."""
    return service.fund(db, purchase_id, p.user_id, escrow.client_of(x_agora_client, user_agent))


@router.post("/purchases/{purchase_id}/check")
def check(purchase_id: str, p: AdultHuman, db: DB) -> dict:
    """Runs the check that pays the seller or refunds the buyer: a human only (review round 2, finding 6)."""
    return service.to_dict(db, service.run_check(db, purchase_id, p.user_id), p.user_id)


@router.post("/purchases/{purchase_id}/abandon")
def abandon(purchase_id: str, p: AdultHuman, db: DB) -> dict:
    """Either side stops before the exchange: cancelled if unpaid, refunded in full if paid."""
    return service.to_dict(db, service.abandon(db, purchase_id, p.user_id), p.user_id)


@router.get("/purchases/{purchase_id}/key")
def key(purchase_id: str, p: Human, db: DB, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return {"key_b64": base64.b64encode(service.key_for_buyer(db, purchase_id, p.user_id)).decode()}


@router.get("/purchases/{purchase_id}/file")
def download(purchase_id: str, p: Human, db: DB) -> FileResponse:
    """Buyer, once exchanged: the same encrypted file that was checked. Open it with the key from `/key`."""
    path = service.package_for_buyer(db, purchase_id, p.user_id)
    return FileResponse(path, media_type="application/octet-stream", filename="agora-file.enc",
                        headers={"Cache-Control": "no-store"})


@router.post("/purchases/{purchase_id}/received")
def received(purchase_id: str, p: AdultHuman, db: DB) -> dict:
    """Buyer: the file opened and its checksum matched on their device."""
    return service.to_dict(db, service.mark_received(db, purchase_id, p.user_id), p.user_id)
