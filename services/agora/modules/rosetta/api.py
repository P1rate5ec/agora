"""Functions other modules may call."""
from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import service
from .models import RosettaConsent, RosettaFeedback, RosettaReport


def blind_spot_report(db: Session, user_id: str) -> dict | None:
    """The stored report (writing it on first use). None without the AI opt-in, without the member's agreement to the
    literature search, or when no report could be produced (nothing to work from, budget spent, search down)."""
    if not service.ai_opted_in(db, user_id):
        return None
    row = service.get_row(db, user_id)
    if row is None or row.state == "new":
        if not service.search_consented(db, user_id):
            return None
        try:
            with db.begin_nested():
                row = service.generate(db, user_id)
        except Exception:  # noqa: BLE001
            return None
    return service.report_dict(db, row)


def export_user_data(db: Session, user_id: str) -> dict:
    row = service.get_row(db, user_id)
    fb = db.execute(select(RosettaFeedback).where(RosettaFeedback.user_id == user_id)).scalars().all()
    return {"search_consent": service.search_consented(db, user_id),
            "report": service.report_dict(db, row) if row and row.state != "new" else None,
            "sent_queries": (row.sent_queries or []) if row else [],
            "feedback": [{"item_key": f.item_key, "verdict": f.verdict} for f in fb]}


def delete_user_data(db: Session, user_id: str) -> None:
    db.execute(delete(RosettaFeedback).where(RosettaFeedback.user_id == user_id))
    db.execute(delete(RosettaReport).where(RosettaReport.user_id == user_id))
    db.execute(delete(RosettaConsent).where(RosettaConsent.user_id == user_id))
    service.forget_member(db, user_id)
    db.flush()
