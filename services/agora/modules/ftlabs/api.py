"""Functions other modules may call. See README.md."""
from __future__ import annotations

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from . import sources, views
from .jobs import run_due
from .models import Card, DataSource, Engagement, EvalLink, Handover, HistoryEntry, Lab, LabStaff, TrainingJob
from .training import estimate, validate_spec  # noqa: F401 - re-export


def engagement_summary(db: Session, engagement_id: str) -> dict | None:
    """Full engagement record (descriptors, cards, evals, hand-over). Caller checks access."""
    e = db.get(Engagement, engagement_id)
    return views.engagement_dict(db, e) if e else None


def export_user_data(db: Session, user_id: str) -> dict:
    def rows(model, *where):
        return db.scalars(select(model).where(or_(*where)))

    iso = lambda dt: dt.isoformat() if dt else None
    return {
        "engagements": [{"id": e.id, "group_id": e.group_id, "status": e.status, "goal": e.goal,
                         "you_requested": e.requested_by == user_id, "you_agreed": e.agreed_by == user_id,
                         "you_accepted": e.accepted_by == user_id,
                         "acceptance_note": e.acceptance_note if e.accepted_by == user_id else ""}
                        for e in rows(Engagement, Engagement.requested_by == user_id, Engagement.agreed_by == user_id,
                                      Engagement.accepted_by == user_id)],
        "data_sources": [{"id": s.id, "descriptor": s.descriptor, "licence": s.licence, "licence_note": s.licence_note,
                          "consent": s.consent if (s.consent or {}).get("by") == user_id else {}, "status": s.status}
                         for s in rows(DataSource, DataSource.added_by == user_id, DataSource.confirmed_by == user_id)],
        "lab_staff": [{"lab_id": s.lab_id, "title": s.title} for s in rows(LabStaff, LabStaff.user_id == user_id)],
        "cards": [{"id": c.id, "kind": c.kind, "version": c.version, "content": c.content}
                  for c in rows(Card, Card.author_id == user_id)],
        "training_runs": [{"id": j.id, "status": j.status, "spec": j.spec, "at": iso(j.created_at)}
                          for j in rows(TrainingJob, TrainingJob.submitted_by == user_id)],
        "handovers": [{"engagement_id": h.engagement_id, "note": h.note, "at": iso(h.created_at)}
                      for h in rows(Handover, Handover.recorded_by == user_id)],
        "actions": [{"engagement_id": h.engagement_id, "kind": h.kind, "note": h.note, "at": iso(h.created_at)}
                    for h in rows(HistoryEntry, HistoryEntry.actor_id == user_id)],
    }


def delete_user_data(db: Session, user_id: str) -> None:
    """Engagement records belong to the group (permission records are kept as evidence, author anonymised). Data the
    person vouched for needs a new confirmation before it is used again."""
    sources.on_person_left(db, user_id)
    for src in db.scalars(select(DataSource).where(or_(DataSource.added_by == user_id, DataSource.confirmed_by == user_id))):
        if (src.consent or {}).get("by") == user_id:
            src.consent = {**src.consent, "by": "deleted"}
    db.flush()
    for col in (Engagement.requested_by, Engagement.agreed_by, Engagement.accepted_by, DataSource.added_by,
                DataSource.confirmed_by, Card.author_id, TrainingJob.submitted_by, Handover.recorded_by,
                EvalLink.recorded_by, EvalLink.answered_by, HistoryEntry.actor_id, Lab.created_by):
        db.execute(update(col.class_).where(col == user_id).values({col.key: "deleted"}))
    for e in db.scalars(select(Engagement).where(Engagement.lab_id.in_(
            select(LabStaff.lab_id).where(LabStaff.user_id == user_id)))):
        if user_id in (e.staff_ids or []):
            e.staff_ids = [s for s in e.staff_ids if s != user_id]
        if e.lead_id == user_id:
            e.lead_id = "deleted"
    for s in db.scalars(select(LabStaff).where(LabStaff.user_id == user_id)):
        db.delete(s)
    db.flush()


PERIODIC_JOBS = [("ftlabs.run_training", run_due, 60)]
