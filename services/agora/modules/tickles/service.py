"""Tickles themselves, proposals and group votes. A proposal reaches the canon only by the members' votes."""
from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from agora.core import events, groups
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.notify import notify

from . import access, canon
from .models import (
    Tickle,
    TickleBranch,
    TickleCanon,
    TickleEvidence,
    TickleProposal,
    TickleReality,
    TickleRevision,
    TickleVote,
)

KINDS = ("hypothetical", "worldbuilding", "scifi_real")
VISIBILITIES = ("public", "private")
EXPIRY_DAYS = 14
MAX_OPEN_PER_MEMBER = 10
MAX_OPEN_BRANCHES = 20


def threshold_for(member_count: int) -> int:
    """Yes votes needed. Half the group (at least 2) up to 10 members, then 5 + ceil(sqrt(n - 10)); never above n."""
    n = max(member_count, 0)
    need = max(2, math.ceil(0.5 * n)) if n <= 10 else 5 + math.ceil(math.sqrt(n - 10))
    return max(1, min(need, n))


def aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)  # SQLite hands back naive datetimes


def is_expired(p: TickleProposal, now: datetime | None = None) -> bool:
    return aware(p.created_at) + timedelta(days=EXPIRY_DAYS) <= aware(now or utcnow())


# ---- tickles ---------------------------------------------------------------------------------------------------
def create_tickle(db: Session, user_id: str, group_id: str, title: str, premise: str, kind: str, visibility: str) -> Tickle:
    if kind not in KINDS:
        raise BadRequest(f"kind must be one of {', '.join(KINDS)}")
    if visibility not in VISIBILITIES:
        raise BadRequest("visibility must be public or private")
    if not groups.is_member(db, group_id, user_id):
        raise NotFound("group not found")  # do not reveal groups the caller is not in
    t = Tickle(group_id=group_id, created_by=user_id, title=title.strip(), premise=premise.strip(), kind=kind,
               visibility=visibility, status="open")
    access.require_writer(db, t, user_id)
    if access.is_agent(db, user_id) and visibility == "public":
        raise Forbidden("a person has to make a tickle public")
    if len(t.title) < 3:
        raise BadRequest("give it a title")
    access.check_text(title, premise)
    _rate(db, user_id, "tickles.create", 20)
    db.add(t)
    db.flush()
    events.publish(db, "tickles.created", {"tickle_id": t.id, "group_id": group_id, "created_by": user_id,
                                           "kind": kind, "visibility": visibility})
    return t


def _rate(db: Session, user_id: str, action: str, per_day: int) -> None:
    from agora.modules.moderation import api as mod

    if not mod.allow_action(db, user_id, action, per_day, 86400):
        raise Conflict("that is a lot for one day; try again tomorrow")


def list_tickles(db: Session, user_id: str, group_id: str | None = None, visibility: str | None = None,
                 limit: int = 200, offset: int = 0) -> list[Tickle]:
    mine = [g.id for g in groups.groups_of(db, user_id)]
    stmt = select(Tickle).where(or_(Tickle.visibility == "public", Tickle.group_id.in_(mine)))
    if group_id:
        stmt = stmt.where(Tickle.group_id == group_id)
    if visibility:
        stmt = stmt.where(Tickle.visibility == visibility)
    hidden = access.blocked_ids(db, user_id)
    if hidden:  # in the query, so a page is not short because of blocks
        stmt = stmt.where(or_(Tickle.group_id.in_(mine), Tickle.created_by.notin_(hidden)))
    rows = db.execute(stmt.order_by(Tickle.created_at.desc(), Tickle.id).limit(limit).offset(offset)).scalars().all()
    return [t for t in rows if access.can_see(db, t, user_id)]


def edit_tickle(db: Session, t: Tickle, user_id: str, title: str | None, premise: str | None,
                visibility: str | None, archived: bool | None) -> Tickle:
    if not access.can_manage(db, t, user_id):
        raise Forbidden("only the person who started it or a group admin can change it")
    if title is not None:
        if len(title.strip()) < 3:
            raise BadRequest("give it a title")
        access.check_text(title)
        t.title = title.strip()
    if premise is not None:
        access.check_text(premise)
        t.premise = premise.strip()
    if visibility is not None and visibility != t.visibility:
        if visibility == "public" and _others_contributed(db, t, user_id):
            raise Conflict("others have added to it while it was private, so it stays private")
        t.visibility = visibility
    if archived is not None:
        t.status = "archived" if archived else "open"
    db.flush()
    return t


def _others_contributed(db: Session, t: Tickle, user_id: str) -> bool:
    for model, col in ((TickleProposal, TickleProposal.proposer_id), (TickleEvidence, TickleEvidence.user_id)):
        if db.execute(select(model.id).where(model.tickle_id == t.id, col != user_id).limit(1)).first():
            return True
    return False


def delete_tickle(db: Session, t: Tickle, user_id: str) -> None:
    """Only a tickle nobody else has added to can be deleted; otherwise it is archived, so work is not lost."""
    if not access.can_manage(db, t, user_id):
        raise Forbidden("only the person who started it or a group admin can delete it")
    if _others_contributed(db, t, user_id):
        raise Conflict("others have added to it; archive it instead")
    purge(db, t)


def purge(db: Session, t: Tickle) -> None:
    from sqlalchemy import delete

    from .models import TickleEvidenceVote

    pids = select(TickleProposal.id).where(TickleProposal.tickle_id == t.id)
    cids = select(TickleCanon.id).where(TickleCanon.tickle_id == t.id)
    eids = select(TickleEvidence.id).where(TickleEvidence.tickle_id == t.id)
    db.execute(delete(TickleVote).where(TickleVote.proposal_id.in_(pids)))
    db.execute(delete(TickleRevision).where(TickleRevision.canon_id.in_(cids)))
    db.execute(delete(TickleEvidenceVote).where(TickleEvidenceVote.evidence_id.in_(eids)))
    for model in (TickleProposal, TickleCanon, TickleBranch, TickleEvidence, TickleReality):
        db.execute(delete(model).where(model.tickle_id == t.id))
    db.delete(t)
    db.flush()


# ---- proposals -------------------------------------------------------------------------------------------------
def propose(db: Session, tickle_id: str, user_id: str, text: str, parent_canon_id: str | None = None,
            branch_id: str | None = None, branch_name: str = "", replaces_canon_id: str | None = None) -> TickleProposal:
    """Add to the main line, continue a branch, fork after an entry (`parent_canon_id`), or rewrite an entry."""
    t = access.get_tickle(db, tickle_id, user_id, lock=True)
    access.require_writer(db, t, user_id)
    text, branch_name = text.strip(), branch_name.strip()
    if not text:
        raise BadRequest("text is empty")
    access.check_text(text, branch_name)
    if sum(bool(x) for x in (parent_canon_id, branch_id, replaces_canon_id)) > 1:
        raise BadRequest("choose one: fork, continue a branch, or rewrite an entry")
    base = None
    for ref, field in ((parent_canon_id, "parent_canon_id"), (replaces_canon_id, "replaces_canon_id")):
        if not ref:
            continue
        entry = db.get(TickleCanon, ref)
        if entry is None or entry.tickle_id != t.id or entry.removed:
            raise BadRequest(f"{field} is not an entry of this tickle's canon")
        if field == "replaces_canon_id":
            base, branch_id = entry.revision, None
    if branch_id:
        branch = db.get(TickleBranch, branch_id)
        if branch is None or branch.tickle_id != t.id:
            raise BadRequest("branch_id is not a branch of this tickle")
    if parent_canon_id:
        n = db.scalar(select(func.count()).select_from(TickleBranch).where(TickleBranch.tickle_id == t.id))
        if n >= MAX_OPEN_BRANCHES:
            raise Conflict("this tickle has as many branches as it can hold")
    mine = db.execute(select(TickleProposal.text).where(
        TickleProposal.tickle_id == t.id, TickleProposal.proposer_id == user_id, TickleProposal.status == "open")).scalars().all()
    if text in mine:
        raise Conflict("you already proposed exactly this")
    if len(mine) >= MAX_OPEN_PER_MEMBER:
        raise Conflict(f"you have {MAX_OPEN_PER_MEMBER} open proposals here; wait for votes or withdraw one")
    _rate(db, user_id, "tickles.propose", 50)
    p = TickleProposal(tickle_id=t.id, proposer_id=user_id, by_agent=access.is_agent(db, user_id), text=text,
                       parent_canon_id=parent_canon_id or None, branch_id=branch_id or None,
                       branch_name=branch_name if parent_canon_id else "", replaces_canon_id=replaces_canon_id or None,
                       base_revision=base, status="open")
    db.add(p)
    db.flush()
    events.publish(db, "tickles.proposal_created", {"proposal_id": p.id, "tickle_id": t.id, "group_id": t.group_id,
                                                    "proposer_id": user_id, "by_agent": p.by_agent})
    return p


def list_proposals(db: Session, tickle_id: str, user_id: str, status: str | None = None, limit: int = 100,
                   offset: int = 0) -> list[TickleProposal]:
    t = access.get_tickle(db, tickle_id, user_id)
    if status and status not in ("open", "accepted", "rejected", "withdrawn"):
        raise BadRequest("status must be open, accepted, rejected or withdrawn")
    stmt = select(TickleProposal).where(TickleProposal.tickle_id == t.id, TickleProposal.status != "removed")
    if status:
        stmt = stmt.where(TickleProposal.status == status)
    hidden = access.blocked_ids(db, user_id)
    if hidden:
        stmt = stmt.where(TickleProposal.proposer_id.notin_(hidden))
    return list(db.execute(stmt.order_by(TickleProposal.created_at, TickleProposal.id)
                           .limit(limit).offset(offset)).scalars().all())


def _load_proposal(db: Session, proposal_id: str, user_id: str) -> tuple[Tickle, TickleProposal]:
    """Lock the tickle first, then read the proposal fresh, so votes and edits happen one after another."""
    tid = db.execute(select(TickleProposal.tickle_id).where(TickleProposal.id == proposal_id)).scalar_one_or_none()
    if tid is None:
        raise NotFound("proposal not found")
    t = access.get_tickle(db, tid, user_id, lock=True)  # 404 for people who cannot see the tickle
    p = db.execute(select(TickleProposal).where(TickleProposal.id == proposal_id)
                   .execution_options(populate_existing=True)).scalar_one_or_none()
    if p is None or p.status == "removed" or access.blocked(db, user_id, p.proposer_id):
        raise NotFound("proposal not found")
    return t, p


def edit_proposal(db: Session, proposal_id: str, user_id: str, text: str) -> TickleProposal:
    t, p = _load_proposal(db, proposal_id, user_id)
    if p.proposer_id != user_id:
        raise Forbidden("only the person who proposed it can change it")
    access.require_writer(db, t, user_id)
    if p.status != "open" or is_expired(p):
        raise Conflict("voting on this proposal is closed")
    text = text.strip()
    if not text:
        raise BadRequest("text is empty")
    access.check_text(text)
    if text != p.text:
        from sqlalchemy import delete

        db.execute(delete(TickleVote).where(TickleVote.proposal_id == p.id))  # they voted for other words
        p.text, p.edited_at = text, utcnow()
        db.flush()
    return p


def withdraw_proposal(db: Session, proposal_id: str, user_id: str) -> TickleProposal:
    t, p = _load_proposal(db, proposal_id, user_id)
    if p.proposer_id != user_id:
        raise Forbidden("only the person who proposed it can withdraw it")
    if p.status != "open":
        raise Conflict("voting on this proposal is closed")
    close(db, t, p, "withdrawn", "withdrawn")
    return p


# ---- voting ----------------------------------------------------------------------------------------------------
def counts(db: Session, p: TickleProposal, voter_ids: list[str]) -> tuple[int, int]:
    """(yes, no) among current human members."""
    allowed = set(voter_ids)
    rows = db.execute(select(TickleVote.user_id, TickleVote.vote).where(TickleVote.proposal_id == p.id)).all()
    return (sum(1 for u, v in rows if u in allowed and v == "yes"), sum(1 for u, v in rows if u in allowed and v == "no"))


def close(db: Session, t: Tickle, p: TickleProposal, status: str, reason: str, now: datetime | None = None) -> None:
    ids = access.voters(db, t.group_id)
    p.final_yes, p.final_no = counts(db, p, ids)
    p.final_members, p.final_threshold = len(ids), threshold_for(len(ids))
    p.status, p.close_reason, p.closed_at = status, reason, now or utcnow()
    db.flush()
    if status != "rejected":
        return
    events.publish(db, "tickles.proposal_rejected", {"proposal_id": p.id, "tickle_id": t.id, "group_id": t.group_id,
                                                     "proposer_id": p.proposer_id, "reason": reason})
    tell(db, t, p.proposer_id, "tickles.proposal_rejected", "Your proposal did not join the canon", p.id)


def tell(db: Session, t: Tickle, user_id: str, kind: str, title: str, proposal_id: str) -> None:
    if user_id != "deleted" and access.can_see(db, t, user_id):  # never to someone who has since lost access
        notify(db, user_id, kind, title, f"In \"{t.title}\".", {"tickle_id": t.id, "proposal_id": proposal_id})


def settle(db: Session, t: Tickle, p: TickleProposal, now: datetime | None = None) -> None:
    """Close the proposal if it is due: expired, carried (threshold met and more yes than no) or unreachable."""
    if p.status != "open":
        return
    if is_expired(p, now):
        close(db, t, p, "rejected", "expired", now)
        return
    if t.status != "open":
        return
    ids = access.voters(db, t.group_id)
    need = threshold_for(len(ids))
    yes, no = counts(db, p, ids)
    if yes >= need and yes > no:
        canon.accept(db, t, p)
    elif len(ids) - no < need:  # even if everyone left said yes it could not pass
        close(db, t, p, "rejected", "outvoted")


def vote(db: Session, proposal_id: str, user_id: str, value: str) -> TickleProposal:
    t, p = _load_proposal(db, proposal_id, user_id)
    if value not in ("yes", "no", "clear"):
        raise BadRequest("vote must be yes, no or clear")
    access.require_human_member(db, t, user_id, "vote")
    if p.status == "open" and is_expired(p):
        settle(db, t, p)
        return p
    if p.status != "open":
        raise Conflict("voting on this proposal is closed")
    access.require_open(db, t)
    row = db.execute(select(TickleVote).where(TickleVote.proposal_id == p.id, TickleVote.user_id == user_id)
                     .execution_options(populate_existing=True)).scalar_one_or_none()
    if value == "clear":
        if row is not None:
            db.delete(row)
    elif row is None:
        db.add(TickleVote(proposal_id=p.id, user_id=user_id, vote=value))
    else:
        row.vote = value
    db.flush()
    settle(db, t, p)
    return p


def resettle(db: Session, *, group_id: str | None = None, now: datetime | None = None) -> int:
    """Re-count open proposals (after membership changes, or on the clock); returns how many closed."""
    stmt = select(TickleProposal.id, TickleProposal.tickle_id).where(TickleProposal.status == "open")
    if group_id:
        stmt = stmt.where(TickleProposal.tickle_id.in_(select(Tickle.id).where(Tickle.group_id == group_id)))
    n = 0
    for pid, tid in db.execute(stmt.order_by(TickleProposal.tickle_id, TickleProposal.created_at)).all():
        t = db.execute(select(Tickle).where(Tickle.id == tid).with_for_update()
                       .execution_options(populate_existing=True)).scalar_one_or_none()
        p = db.execute(select(TickleProposal).where(TickleProposal.id == pid)
                       .execution_options(populate_existing=True)).scalar_one_or_none()
        if t is None or p is None or p.status != "open":
            continue
        settle(db, t, p, now)
        n += p.status != "open"
    return n


def expire_due(db: Session, now: datetime | None = None) -> int:
    """Reject open proposals older than 14 days. Safe to call from any periodic job; returns how many were closed."""
    now = aware(now or utcnow())
    stmt = select(TickleProposal).where(TickleProposal.status == "open",
                                        TickleProposal.created_at <= now - timedelta(days=EXPIRY_DAYS))
    n = 0
    for p in db.execute(stmt.order_by(TickleProposal.tickle_id)).scalars().all():
        t = db.execute(select(Tickle).where(Tickle.id == p.tickle_id).with_for_update()).scalar_one_or_none()
        db.refresh(p)
        if t is None or p.status != "open" or not is_expired(p, now):
            continue
        close(db, t, p, "rejected", "expired", now)
        n += 1
    return n
