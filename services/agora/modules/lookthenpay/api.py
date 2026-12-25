"""Functions other modules may call (Look, Then Pay)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from . import endings, listings, service


def create_listing(db: Session, seller_id: str, title: str, descriptor: dict, assertions: list[dict],
                   artifact_sha256: str, price_minor: int, currency: str = "USD") -> dict:
    return listings.to_dict(listings.create(db, seller_id, title, descriptor, assertions, artifact_sha256,
                                            price_minor, currency))


def purchase_status(db: Session, purchase_id: str) -> dict:
    """No permission check: callers must check the viewer is the buyer or seller."""
    return service.to_dict(db, service.get_purchase(db, purchase_id))


def run_check(db: Session, purchase_id: str) -> dict:
    """System trigger (e.g. an operator's script): check then exchange or refund+wipe."""
    return service.to_dict(db, service.run_check(db, purchase_id, None))


def sweep(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Job: time-outs, late payments, clean-up retries, orphaned folders."""
    return endings.sweep(db, now)


def purge_held(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Job: only removes held files and keys whose time is over; no money, safe while the feature is off."""
    return endings.purge_held(db, now)


def export_user_data(db: Session, user_id: str) -> dict:
    return endings.export_user_data(db, user_id)


def delete_user_data(db: Session, user_id: str) -> None:
    endings.delete_user_data(db, user_id)


PERIODIC_JOBS = [("lookthenpay.sweep", sweep, 900), ("lookthenpay.purge_held", purge_held, 3600)]
