"""Report to Agora's moderators; removal by a group admin or a platform moderator."""
from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import BadRequest, Forbidden, NotFound
from agora.core.notify import notify

from . import access, canon, meter, service
from .models import Tickle, TickleCanon, TickleEvidence, TickleProposal, TickleReport

TARGETS = ("tickle", "proposal", "canon", "evidence")
_MODELS = {"tickle": Tickle, "proposal": TickleProposal, "canon": TickleCanon, "evidence": TickleEvidence}


def _find(db: Session, target: str, target_id: str):
    if target not in TARGETS:
        raise BadRequest(f"target must be one of {', '.join(TARGETS)}")
    row = db.get(_MODELS[target], target_id)
    if row is None:
        raise NotFound("not found")
    t = row if target == "tickle" else db.get(Tickle, row.tickle_id)
    if t is None:
        raise NotFound("not found")
    return t, row


def _excerpt(target: str, row) -> str:
    if target == "tickle":
        return f"{row.title}\n{row.premise}"
    if target == "evidence":
        return f"{row.title}\n{row.url}\n{row.note}"
    return row.text


def report(db: Session, user_id: str, target: str, target_id: str, reason: str, details: str) -> str:
    from agora.modules.moderation import api as mod

    t, row = _find(db, target, target_id)
    if not access.can_see(db, t, user_id):
        raise NotFound("not found")
    # the words travel with the report: moderators are not members of private groups
    body = f"Tickles {target} in tickle {t.id}. {details.strip()[:500]}\n---\n{_excerpt(target, row)[:1200]}"
    if not mod.allow_action(db, user_id, f"tickles.rep.{target_id[:40]}", 1, 86400):
        return ""  # the same person, the same thing, the same day: already in the queue
    _count(db, t, target, target_id, reason)
    rid = mod.report(db, user_id, "other", f"tickles:{target}:{target_id}", reason, body)
    for uid in groups.member_ids(db, t.group_id, humans_only=True):
        if uid != user_id and access.is_admin(db, t.group_id, uid):
            notify(db, uid, "tickles.reported", "Something in a tickle was reported", f"In \"{t.title}\".",
                   {"tickle_id": t.id})
    return rid


def _count(db: Session, t: Tickle, target: str, target_id: str, reason: str) -> None:
    db.execute(select(Tickle.id).where(Tickle.id == t.id).with_for_update()).first()
    row = _reported(db, target, target_id)
    if row is None:
        row = TickleReport(tickle_id=t.id, target=target, target_id=target_id, reports=0)
        db.add(row)
    row.reports += 1
    row.reason = reason[:32]
    db.flush()


def _reported(db: Session, target: str, target_id: str) -> TickleReport | None:
    return db.execute(select(TickleReport).where(TickleReport.target == target, TickleReport.target_id == target_id)
                      .execution_options(populate_existing=True)).scalar_one_or_none()


def _author(target: str) -> str:
    return {"tickle": "created_by", "evidence": "user_id", "canon": "author_id", "proposal": "proposer_id"}[target]


def queue(db: Session, limit: int = 100) -> list[dict[str, Any]]:
    out = []
    for r in db.execute(select(TickleReport).order_by(TickleReport.reports.desc(), TickleReport.created_at)
                        .limit(limit)).scalars():
        try:
            t, row = _find(db, r.target, r.target_id)
        except NotFound:
            continue
        out.append({"target": r.target, "target_id": r.target_id, "reports": r.reports, "reason": r.reason,
                    "text": _excerpt(r.target, row), "visibility": t.visibility,
                    "author_id": getattr(row, _author(r.target)), "created_at": r.created_at.isoformat()})
    return out


def _clear(db: Session, target: str, target_id: str) -> None:
    db.execute(delete(TickleReport).where(TickleReport.target == target, TickleReport.target_id == target_id))


def keep(db: Session, target: str, target_id: str) -> str:
    """Staff looked and it stays. A later report brings it back to the queue. Returns the author's id."""
    _t, row = _find(db, target, target_id)
    if _reported(db, target, target_id) is None:
        raise NotFound("not found")
    _clear(db, target, target_id)
    db.flush()
    return getattr(row, _author(target))


def remove(db: Session, user_id: str, target: str, target_id: str, *, staff: bool = False) -> str:
    """Returns the author's id. Take content down. Group admins: their group's tickles. `staff`: a platform moderator, anywhere."""
    t, row = _find(db, target, target_id)
    if not staff:
        if not access.can_see(db, t, user_id):
            raise NotFound("not found")
        if not access.is_admin(db, t.group_id, user_id):
            raise Forbidden("group admins only")
    db.execute(select(Tickle.id).where(Tickle.id == t.id).with_for_update()).first()
    db.refresh(row)
    author = getattr(row, _author(target))
    _clear(db, target, target_id)
    if target == "tickle":
        service.purge(db, t)
    elif target == "evidence":
        meter.drop(db, row)
    elif target == "canon":
        row.removed, row.text = True, ""
        for rev in canon.revisions(db, row.id):
            rev.text = ""
        for p in db.execute(select(TickleProposal).where(TickleProposal.tickle_id == t.id,
                                                         TickleProposal.canon_id == row.id)).scalars():
            p.text = ""
    else:
        if row.status == "accepted":
            raise BadRequest("it is in the canon now; remove the canon entry")
        row.status, row.text = "removed", ""
    db.flush()
    if author and author not in (user_id, "deleted"):
        notify(db, author, "tickles.removed", "Something you added to a tickle was removed",
               "It was removed by a group admin or a moderator.", {} if target == "tickle" else {"tickle_id": t.id})
    return author
