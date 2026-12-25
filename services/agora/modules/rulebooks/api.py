"""Functions other modules may call. A rulebook is an agreement between members, not law."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import owners, service
from .models import Acknowledgement, MemberExit, Objection, Rulebook
from .people import DELETED

STATEMENT = service.STATEMENT
TEMPLATES = service.TEMPLATES


def default_owners(db: Session, group_id: str, subject_id: str | None = None) -> dict | None:
    """Default owners for a new group title from the active rulebook, or None if the group has none (or has nobody
    who could own). Returns {owners: [{user_id|None, name?, share_bps, basis}] (sum 10000), contributor_ids,
    rulebook_id, template, version, notice, notes, objection_until, statement}. Deterministic for the same ledger
    state."""
    return owners.default_owners(db, group_id, subject_id)


def active_rulebook(db: Session, group_id: str) -> dict | None:
    rb = service.active(db, group_id)
    return service.to_dict(rb) if rb else None


def export_user_data(db: Session, user_id: str) -> dict:
    return {"statement": STATEMENT,
            "proposed": [service.to_dict(r) for r in db.execute(select(Rulebook).where(Rulebook.proposed_by == user_id)).scalars()],
            "objections": [{"id": o.id, "group_id": o.group_id, "title_id": o.title_id, "reason": o.reason,
                            "created_at": o.created_at.isoformat(),
                            "withdrawn_at": o.withdrawn_at.isoformat() if o.withdrawn_at else None}
                           for o in db.execute(select(Objection).where(Objection.user_id == user_id)).scalars()],
            "exits": [{"group_id": e.group_id, "rule": e.rule, "at": e.at.isoformat()}
                      for e in db.execute(select(MemberExit).where(MemberExit.user_id == user_id)).scalars()],
            "acknowledgements_recorded": [
                {"id": a.id, "group_id": a.group_id, "office": a.office, "statement": a.statement,
                 "acknowledged_on": a.acknowledged_on.isoformat()}
                for a in db.execute(select(Acknowledgement).where(Acknowledgement.added_by == user_id)).scalars()]}


def delete_user_data(db: Session, user_id: str) -> None:
    """Objections and exits are personal: delete. Rulebooks and acknowledgements belong to the group: keep, and
    anonymise who added them."""
    for o in db.execute(select(Objection).where(Objection.user_id == user_id)).scalars():
        db.delete(o)
    for e in db.execute(select(MemberExit).where(MemberExit.user_id == user_id)).scalars():
        db.delete(e)
    for r in db.execute(select(Rulebook).where(Rulebook.proposed_by == user_id)).scalars():
        r.proposed_by = DELETED
    for a in db.execute(select(Acknowledgement).where(Acknowledgement.added_by == user_id)).scalars():
        a.added_by = DELETED
    db.flush()
