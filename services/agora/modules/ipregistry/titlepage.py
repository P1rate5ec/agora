"""Editing and deleting a title page (not its claims: owners, terms and co-signatures have their own rules)."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import Conflict

from . import optional, people, versions
from . import titles as TT
from .models import IPChange, IPEdge, IPEvent, IPTerms, IPTitle
from .service import disclosure_check


def edit(db: Session, t: IPTitle, title: str | None, visibility: str | None, patent_safe: bool | None,
         acknowledged: bool | None, actor_id: str | None = None) -> IPTitle:
    """Name on the page, who can see it, patent-safe mode. Owners and terms have their own rules."""
    meta = dict(t.meta or {})
    if patent_safe is not None:
        meta["patent_safe"] = patent_safe
    if title is not None:
        if not title.strip():
            raise ValueError("title is required")
        if TT.visibility_of(t) == "public" and title.strip()[:300] != t.title:
            disclosure_check("public", acknowledged)
        t.title = title.strip()[:300]
    was = TT.visibility_of(t)
    if visibility is not None and visibility != was:
        TT.check_visibility(visibility, t.group_id)
        disclosure_check(visibility, acknowledged)
        meta["visibility"] = visibility
        TT._event(db, t.id, "visibility_changed", actor_id, {"to": visibility})
    t.meta = meta
    if TT.visibility_of(t) == "public":
        optional.check_public_text(t.title, t.ownership_basis)
        if was != "public":
            TT.tell_parties(db, t, "ipregistry.title_public", "A title that lists you is now public",
                         "People who have not confirmed are not named on the public page.")
    db.flush()
    return t


def remove(db: Session, t: IPTitle, user_id: str) -> None:
    """Only while nobody else relies on it: no other co-signature, transfer or item built on it."""
    t = TT.lock(db, t)
    others = set(t.cosigned_by or []) - {user_id}
    used = db.scalar(select(IPEdge.id).where(IPEdge.parent_title_id == t.id).limit(1)) is not None
    if t.created_by != user_id:
        raise PermissionError("only the person who made this title can delete it")
    if others or used or TT.open_disputes(t) or TT.history(db, t.id, ("transfer",)):
        raise Conflict("others rely on this title, so it stays; you can make it private instead")
    for model in (IPEdge, IPTerms, IPEvent, IPChange):
        for row in db.execute(select(model).where(model.title_id == t.id)).scalars():
            db.delete(row)
    for row in versions.rows(db, t.id):
        db.delete(row)
    people.forget_item(db, t.id)
    db.delete(t)
    db.flush()
