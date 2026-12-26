"""The buyer takes the file after the exchange: the key, the encrypted package, and the note that it arrived."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.errors import Conflict, NotFound

from . import held, service
from .models import LtpPurchase


def key_for_buyer(db: Session, purchase_id: str, buyer_id: str) -> bytes:
    p = service.get_purchase(db, purchase_id, buyer_id)
    if p.buyer_id != buyer_id or p.state != "exchanged":
        raise NotFound("no key available")
    key = service._seal().release_payload(db, p.key_seal_id)
    if key is None:
        raise Conflict("this file is no longer available for download" if p.wiped_at else "key not released")
    return key


def package_for_buyer(db: Session, purchase_id: str, buyer_id: str) -> Any:
    """Path of the encrypted file, for the buyer once exchanged."""
    p = service.get_purchase(db, purchase_id, buyer_id)
    if p.buyer_id != buyer_id or p.state != "exchanged":
        raise NotFound("no file available")
    path = held.package_path(p.ground_session_id)
    if path is None:
        raise Conflict("this file is no longer available for download")
    return path


def mark_received(db: Session, purchase_id: str, buyer_id: str) -> LtpPurchase:
    p = service._as(db, purchase_id, buyer_id, "buyer", "only the buyer receives the file")
    if p.state != "exchanged":
        raise Conflict("there is nothing to receive yet")
    if not any(h["step"] == "downloaded" for h in p.history or []):
        service.note(p, "downloaded")
        db.flush()
    return p
