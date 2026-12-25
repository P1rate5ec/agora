"""Functions other modules may call. Import lazily: `from agora.modules.frontdesk import api as frontdesk_api`."""
from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from . import notes
from . import service as svc
from .models import Desk, DeskNote, DeskQuestion, DeskStaff


def _key(identifier: str) -> str | None:
    from agora.modules.integrations import api as integ
    parsed = integ.parse_identifier(identifier)
    if not parsed:
        return None
    kind, ident = parsed
    return f"arxiv:{ident.lower()}" if kind == "arxiv" else f"doi:{svc.clean_doi(ident)}"


def desk_for_paper(db: Session, identifier: str) -> dict[str, Any] | None:
    """Public summary of the open desk for a DOI / arXiv id / URL, or None. Used by paper rooms and search to link out."""
    key = _key(identifier)
    d = svc.open_desk(db, Desk.paper_key == key) if key else None
    if d is None:
        return None
    return {"id": d.id, "slug": d.slug, "title": d.title, "path": f"/desk/{d.slug}", "verified_author": d.verified,
            "owner_name": svc.name_of(db, d.owner_id), "accepting_questions": True}


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    """Everything the member wrote or runs. Questions on their desks come without who asked."""
    desks = list(db.scalars(select(Desk).where(Desk.owner_id == user_id)))
    ids = [d.id for d in desks]
    own_notes = db.scalars(select(DeskNote).where((DeskNote.created_by == user_id) | (DeskNote.desk_id.in_(ids))))
    asked = db.execute(select(DeskQuestion, Desk.title).join(Desk, Desk.id == DeskQuestion.desk_id)
                       .where(DeskQuestion.asker_id == user_id)).all()
    received = db.scalars(select(DeskQuestion).where(DeskQuestion.desk_id.in_(ids)))
    return {
        "desks": [{"id": d.id, "paper": d.paper_key, "title": d.title, "status": d.status, "away": d.away,
                   "away_message": d.away_message, "digest": d.digest, "ai_answers": d.ai_answers,
                   "approve_first": d.approve_first, "allow_anonymous": d.allow_anonymous} for d in desks],
        "notes": [notes.note_view(n) | {"desk_id": n.desk_id} for n in own_notes],
        "questions_asked": [{"desk_id": q.desk_id, "paper": t, "text": q.text, "status": q.status,
                             "answer": q.answer if q.status in ("answered", "resolved") else ""} for q, t in asked],
        "staff_of": [{"desk_id": s.desk_id, "accepted": s.accepted_at is not None}
                     for s in db.scalars(select(DeskStaff).where(DeskStaff.user_id == user_id))],
        "questions_on_my_desks": [{"id": q.id, "desk_id": q.desk_id, "text": q.text, "status": q.status, "answer": q.answer,
                                   "answered_by": q.answered_by, "published": q.published} for q in received],
    }


def delete_user_data(db: Session, user_id: str) -> None:
    """Account deletion: the member's desks go with their notes and questions. Questions they asked elsewhere are
    deleted too, except published ones, which stay on the desk's page without any link to them."""
    svc.purge(db, list(db.scalars(select(Desk.id).where(Desk.owner_id == user_id))))
    db.execute(delete(DeskStaff).where(DeskStaff.user_id == user_id))
    db.execute(delete(DeskQuestion).where(DeskQuestion.asker_id == user_id, DeskQuestion.published.is_(False)))
    db.execute(update(DeskQuestion).where(DeskQuestion.asker_id == user_id).values(asker_id=None, token_hash="", asker_blocked=False))
    db.execute(update(DeskQuestion).where(DeskQuestion.answered_by_user == user_id).values(answered_by_user=None))
    db.execute(update(DeskNote).where(DeskNote.created_by == user_id).values(created_by="deleted"))
    db.flush()
