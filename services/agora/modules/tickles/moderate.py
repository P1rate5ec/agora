"""Report to Agora's moderators; removal by a group admin or a platform moderator."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import BadRequest, Forbidden, NotFound
from agora.core.notify import notify

from . import access, canon, meter, service
from .models import Tickle, TickleCanon, TickleEvidence, TickleProposal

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
    rid = mod.report(db, user_id, "other", target_id, reason, body)
    for uid in groups.member_ids(db, t.group_id, humans_only=True):
        if uid != user_id and access.is_admin(db, t.group_id, uid):
            notify(db, uid, "tickles.reported", "Something in a tickle was reported", f"In \"{t.title}\".",
                   {"tickle_id": t.id})
    return rid


def remove(db: Session, user_id: str, target: str, target_id: str, *, staff: bool = False) -> None:
    """Take content down. Group admins: their group's tickles. `staff`: a platform moderator, anywhere."""
    t, row = _find(db, target, target_id)
    if not staff:
        if not access.can_see(db, t, user_id):
            raise NotFound("not found")
        if not access.is_admin(db, t.group_id, user_id):
            raise Forbidden("group admins only")
    db.execute(select(Tickle.id).where(Tickle.id == t.id).with_for_update()).first()
    db.refresh(row)
    author = None
    if target == "tickle":
        author = t.created_by
        service.purge(db, t)
    elif target == "evidence":
        author = row.user_id
        meter.drop(db, row)
    elif target == "canon":
        author = row.author_id
        row.removed, row.text = True, ""
        for rev in canon.revisions(db, row.id):
            rev.text = ""
        for p in db.execute(select(TickleProposal).where(TickleProposal.tickle_id == t.id,
                                                         TickleProposal.canon_id == row.id)).scalars():
            p.text = ""
    else:
        author = row.proposer_id
        if row.status == "accepted":
            raise BadRequest("it is in the canon now; remove the canon entry")
        row.status, row.text = "removed", ""
    db.flush()
    if author and author not in (user_id, "deleted"):
        notify(db, author, "tickles.removed", "Something you added to a tickle was removed",
               "It was removed by a group admin or a moderator.", {} if target == "tickle" else {"tickle_id": t.id})
