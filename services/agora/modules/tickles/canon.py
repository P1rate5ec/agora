"""The canon page: entries in the order the group voted them in, their rewrites, and alternate branches."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import events

from .models import Tickle, TickleBranch, TickleCanon, TickleProposal, TickleRevision

PAGE = 100


def entries(db: Session, tickle_id: str, after: int = 0, limit: int | None = None) -> list[TickleCanon]:
    """Entries in page order, from the one after position `after`."""
    return list(db.execute(select(TickleCanon).where(TickleCanon.tickle_id == tickle_id, TickleCanon.position > after)
                           .order_by(TickleCanon.position).limit(limit)).scalars().all())


def total(db: Session, tickle_id: str) -> int:
    return db.scalar(select(func.count()).select_from(TickleCanon).where(TickleCanon.tickle_id == tickle_id)) or 0


def branches(db: Session, tickle_id: str) -> list[TickleBranch]:
    return list(db.execute(select(TickleBranch).where(TickleBranch.tickle_id == tickle_id)
                           .order_by(TickleBranch.created_at, TickleBranch.id)).scalars().all())


def revisions(db: Session, canon_id: str) -> list[TickleRevision]:
    return list(db.execute(select(TickleRevision).where(TickleRevision.canon_id == canon_id)
                           .order_by(TickleRevision.revision)).scalars().all())


def _branch_name(db: Session, tickle_id: str, wanted: str, after: int) -> str:
    base = wanted or f"Alternative after entry {after}"
    taken = {b.name.lower() for b in branches(db, tickle_id)}
    name, i = base[:80], 2
    while name.lower() in taken or name.lower() == "main":
        name, i = f"{base[:74]} ({i})", i + 1
    return name


def accept(db: Session, t: Tickle, p: TickleProposal) -> None:
    """A carried vote. The caller holds the tickle's row lock."""
    from . import service

    if p.replaces_canon_id:
        entry = db.get(TickleCanon, p.replaces_canon_id)
        if entry is None or entry.removed or entry.revision != p.base_revision:
            service.close(db, t, p, "rejected", "superseded")
            return
        entry.revision += 1
        entry.text, entry.author_id, entry.by_agent, entry.proposal_id = p.text, p.proposer_id, p.by_agent, p.id
        db.add(TickleRevision(canon_id=entry.id, revision=entry.revision, author_id=p.proposer_id,
                              by_agent=p.by_agent, text=p.text))
    else:
        branch_id, parent_id = p.branch_id, p.parent_canon_id
        if parent_id:
            parent = db.get(TickleCanon, parent_id)
            if parent is None or parent.removed:
                service.close(db, t, p, "rejected", "superseded")
                return
            branch = TickleBranch(tickle_id=t.id, name=_branch_name(db, t.id, p.branch_name, parent.position),
                                  from_canon_id=parent.id, created_by=p.proposer_id)
            db.add(branch)
            db.flush()
            branch_id = branch.id
        last = db.execute(select(func.max(TickleCanon.position)).where(TickleCanon.tickle_id == t.id)).scalar() or 0
        entry = TickleCanon(tickle_id=t.id, position=last + 1, proposal_id=p.id, author_id=p.proposer_id,
                            by_agent=p.by_agent, text=p.text, parent_canon_id=parent_id, branch_id=branch_id, revision=1,
                            removed=False)
        db.add(entry)
        db.flush()
        db.add(TickleRevision(canon_id=entry.id, revision=1, author_id=p.proposer_id, by_agent=p.by_agent, text=p.text))
    db.flush()
    p.canon_id = entry.id
    service.close(db, t, p, "accepted", "threshold")
    events.publish(db, "tickles.proposal_accepted", {"proposal_id": p.id, "tickle_id": t.id, "group_id": t.group_id,
                                                     "canon_id": entry.id, "position": entry.position,
                                                     "proposer_id": p.proposer_id})
    service.tell(db, t, p.proposer_id, "tickles.proposal_accepted", "Your proposal joined the canon", p.id)
