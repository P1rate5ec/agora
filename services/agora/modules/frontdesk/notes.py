"""The author's notes. A QUOTABLE note may be shown to any reader. A PRIVATE note (the default) is seen by the desk's
staff only: no reader-facing path loads it (see answering.py), and it reaches a model only when staff ask for a draft."""
from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import embeddings
from agora.core.errors import BadRequest, NotFound

from . import service as svc
from .models import Desk, DeskNote

MAX_NOTES = 200
NOTE_KINDS = ("protocol", "reagent", "instrument", "parameter", "pitfall", "code_data", "faq", "other")


def note_view(n: DeskNote) -> dict[str, Any]:
    return {"id": n.id, "title": n.title, "body": n.body, "kind": n.kind, "quotable": n.quotable,
            "source_question_id": n.source_question_id, "updated_at": n.updated_at.isoformat() if n.updated_at else None}


def _checked(title: str, body: str, kind: str) -> tuple[str, str]:
    title, body = title.strip()[:200], body.strip()
    if not title or not body or len(body) > 8000:
        raise BadRequest("a note needs a title and a text of at most 8000 characters")
    if kind not in NOTE_KINDS:
        raise BadRequest(f"kind must be one of {', '.join(NOTE_KINDS)}")
    svc.check(f"{title}\n{body}", "note")
    return title, body


def list_notes(db: Session, d: Desk) -> list[dict[str, Any]]:
    return [note_view(n) for n in db.scalars(select(DeskNote).where(DeskNote.desk_id == d.id).order_by(DeskNote.created_at, DeskNote.id))]


def add_note(db: Session, d: Desk, user_id: str, title: str, body: str, kind: str = "other", quotable: bool = False,
             source_question_id: str | None = None) -> DeskNote:
    title, body = _checked(title, body, kind)
    svc.lock_desk(db, d.id)
    if db.scalar(select(func.count()).select_from(DeskNote).where(DeskNote.desk_id == d.id)) >= MAX_NOTES:
        raise BadRequest(f"a desk can hold at most {MAX_NOTES} notes")
    n = DeskNote(desk_id=d.id, title=title, body=body, kind=kind, quotable=quotable, created_by=user_id,
                 embedding=embeddings.embed_one(f"{title}\n{body}"), source_question_id=source_question_id)
    db.add(n)
    db.flush()
    return n


def get_note(db: Session, d: Desk, note_id: str) -> DeskNote:
    n = db.get(DeskNote, note_id)
    if n is None or n.desk_id != d.id:
        raise NotFound("note not found")
    return n


def edit_note(db: Session, d: Desk, note_id: str, title: str | None = None, body: str | None = None,
              kind: str | None = None, quotable: bool | None = None) -> DeskNote:
    n = get_note(db, d, note_id)
    kind = n.kind if kind is None else kind
    n.title, n.body = _checked(n.title if title is None else title, n.body if body is None else body, kind)
    n.kind, n.quotable = kind, n.quotable if quotable is None else quotable
    n.embedding = embeddings.embed_one(f"{n.title}\n{n.body}")
    db.flush()
    return n


def delete_note(db: Session, d: Desk, note_id: str) -> None:
    db.delete(get_note(db, d, note_id))
    db.flush()
