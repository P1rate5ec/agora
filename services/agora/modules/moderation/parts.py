"""A report about a whole that several people wrote in (a deal and its dispute, a paper and its figures).

Members report what they see on the screen, which is often the whole. Staff see its parts under it, each with its own
author, and can point the report at the part that is meant: then the decision, the notice and the appeal are about that
part and the person who wrote it. Which part belongs to what is `within` in the modules' reportable.py."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import release
from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.models import User

from . import content, reports
from .models import Report

MOST = 40  # parts of one kind shown under a report, the newest


def _written(model: Any) -> str | None:
    """The column that says when a row was written; not every table has the usual one."""
    return next((c for c in ("created_at", "submitted_at", "updated_at") if hasattr(model, c)), None)


def _rows(db: Session, parent: content.Surface, row: Any) -> list[tuple[content.Surface, Any]]:
    out: list[tuple[content.Surface, Any]] = []
    for s in content.surfaces().values():
        if s.within is None or s.within[0] != parent.ref or not release.is_running(s.module):
            continue
        _, column, *own = s.within
        if callable(column):
            where = column(row)
        else:
            value = getattr(row, own[0] if own else parent.by)
            if value is None:
                continue
            where = getattr(s.model, column) == value
        when = _written(s.model)
        q = select(s.model).where(where).order_by(getattr(s.model, when).desc() if when else s.model.id)
        out += [(s, r) for r in db.scalars(q.limit(MOST))]
    return out


def _target(s: content.Surface, row: Any) -> str:
    return f"{s.ref}:{getattr(row, s.by)}"


def of(db: Session, rep: Report) -> list[dict[str, Any]]:
    """[{target_id, label, text, removed, author_id, author_name, author_hidden, written_at}], only parts with words."""
    found = content.find(db, rep.target_kind, rep.target_id)
    if found is None or found[1] is None:
        return []
    out: list[dict[str, Any]] = []
    for s, row in _rows(db, *found):
        if not (text := content.words(db, s, row)):
            continue
        hidden, author = s.is_anonymous(row), s.author_of(db, row)
        user = db.get(User, author) if author and not hidden else None
        out.append({"target_id": _target(s, row), "label": s.label, "text": text, "author_hidden": hidden,
                    "removed": content.is_removed(db, content.KIND, _target(s, row)), "author_id": None if hidden else author,
                    "author_name": user.display_name or "Member" if user is not None else None,
                    "written_at": getattr(row, _written(s.model) or "", None)})
    return out


def point_at(db: Session, report_id: str, actor_id: str, target_id: str) -> Report:
    """From now on the report is about this part of what was reported. The reporter, the reason and the words stay."""
    from . import service

    service.serialize(db, f"moderation.resolve:{report_id}")
    rep = service._report(db, report_id)
    db.refresh(rep)
    if rep.status == "resolved":
        raise Conflict("already resolved")
    if rep.status == reports.AWAITING:
        raise BadRequest("a suspension or ban is waiting for a second person: that decision comes first")
    found = content.find(db, rep.target_kind, rep.target_id)
    part = next((x for x in _rows(db, *found) if _target(*x) == target_id), None) if found and found[1] is not None else None
    if part is None:
        raise NotFound("this is not a part of what was reported")
    before = {"kind": rep.target_kind, "target_id": rep.target_id, "target_user_id": rep.target_user_id}
    rep.target_kind, rep.target_id = content.KIND, target_id
    rep.target_user_id, rep.target_set_by = part[0].author_of(db, part[1]), None
    service.audit(db, actor_id, "report.point_at", "report", rep.id, {"before": before, "target_id": target_id})
    db.flush()
    return rep
