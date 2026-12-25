"""Functions other modules may call. Evidence only: inventorship/authorship are legal or editorial decisions."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import exports, sealing, service
from .models import HHRecord
from .userdata import delete_user_data as delete_user_data  # noqa: PLC0414 - re-export
from .userdata import export_user_data as export_user_data  # noqa: PLC0414 - re-export

STATEMENT = service.STATEMENT


def get_record(db: Session, record_id: str, viewer_id: str | None = None) -> dict | None:
    r = db.get(HHRecord, record_id)
    if r is None or (viewer_id is not None and not service.can_view(db, r, viewer_id)):
        return None
    return service.record_dict(db, r, viewer_id)


def records_for_item(db: Session, item_id: str, viewer_id: str | None = None) -> list[dict]:
    rows = db.execute(select(HHRecord).where(HHRecord.item_id == item_id)).scalars()
    return [service.record_dict(db, r, viewer_id) for r in rows
            if viewer_id is None or service.can_view(db, r, viewer_id)]


def journal_statement(db: Session, record_id: str) -> dict | None:
    r = db.get(HHRecord, record_id)
    return exports.journal_statement(db, r) if r else None


def verify_export(db: Session, record: dict) -> dict:
    """Verdict on an exported record file: unchanged | changed | not_recognised."""
    return sealing.check(db, record)


__all__ = ["STATEMENT", "delete_user_data", "export_user_data", "get_record",
           "journal_statement", "records_for_item", "verify_export"]
