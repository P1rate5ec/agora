"""Reddit-style Radiants from votes (the founder, 2026-12-10: "it should work the same way Reddit does").

- Every votable thing is a `ReputationItem`: forum questions and Home posts are **posts**; forum answers, replies and
  Home replies are **comments**. A Home like is an upvote (the Home feed has no downvote).
- A member's post Radiants = sum over their posts of `item_radiants(net)`, same for comments. Like Reddit, the first
  votes count one for one and a very popular item earns less per vote (`full_value_votes`, `diminishing_scale`), one
  item's downvotes cost at most `item_floor`, and each total stops at `kind_floor`.
- Votes move Radiants both ways, like Reddit. The rank badge never drops (service.rank keeps the highest step).
- Anti-abuse (proposal): your own votes never count (the forum refuses them anyway); AI agents never vote or earn;
  blocked pairs, accounts younger than `min_voter_account_age_hours`, banned or deleted voters, and anything past
  `pair_votes_per_window` votes from one member to one author in `pair_window_days` are stored but not counted.
  Anonymous items earn nothing (a visible tick could unmask the author). Items in a group with recognition off earn
  nothing. A moderator removal stops an item counting; a restore brings it back.
"""
from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.core.models import User

from . import rules as R
from .models import ReputationItem, ReputationVote

KINDS = ("post", "comment")


def cfg() -> dict[str, Any]:
    return dict(R.rules().get("karma") or {})


def item_radiants(net: int) -> int:
    """Radiants one item earns its author for a net vote score (Reddit-like diminishing returns past the start)."""
    c = cfg()
    full, scale, floor = int(c.get("full_value_votes", 50)), float(c.get("diminishing_scale", 25)), int(c.get("item_floor", -15))
    if net < 0:
        return max(net, floor)
    if net <= full:
        return net
    return full + math.floor(scale * math.log2(net / full))


def _aware(d: datetime | None) -> datetime | None:
    return d.replace(tzinfo=UTC) if d is not None and d.tzinfo is None else d


def _voter_counts(db: Session, voter: User | None, author_id: str, group_id: str | None) -> bool:
    from . import service as svc

    c = cfg()
    if not svc.is_human_member(voter) or voter is None or voter.id == author_id or voter.owner_user_id == author_id:
        return False
    created = _aware(voter.created_at)
    if created and utcnow() - created < timedelta(hours=float(c.get("min_voter_account_age_hours", 24))):
        return False
    if svc._blocked(db, voter.id, author_id) or not svc.recognition_enabled(db, group_id):
        return False
    since = utcnow() - timedelta(days=int(c.get("pair_window_days", 30)))
    used = db.execute(select(func.count()).select_from(ReputationVote).where(
        ReputationVote.voter_id == voter.id, ReputationVote.author_id == author_id, ReputationVote.counted.is_(True),
        ReputationVote.value != 0, ReputationVote.cast_at >= since)).scalar_one()
    return int(used) < int(c.get("pair_votes_per_window", 10))


def _item(db: Session, source: str, item_id: str) -> ReputationItem | None:
    return db.execute(select(ReputationItem).where(ReputationItem.source == source,
                                                   ReputationItem.item_id == item_id)).scalar_one_or_none()


# The module each vote source belongs to: votes from a switched-off module count for nothing while it is off.
SOURCE_MODULE = {"questions": "questions", "home": "feed"}


def source_running(source: str) -> bool:
    from agora.core import release

    module = SOURCE_MODULE.get(source, source)
    return module in release.state().modules and release.is_running(module)


def record_vote(db: Session, *, source: str, kind: str, item_id: str, voter_id: str, value: int,
                author_id: str | None = None, group_id: str | None = None, anonymous: bool = False) -> bool:
    """Store one member's current vote on an item. Returns True when the author's Radiants may have changed."""
    if kind not in KINDS or value not in (-1, 0, 1) or not item_id or not voter_id:
        return False
    if not (cfg().get("sources") or {}).get(source, False) or not source_running(source):
        return False
    item = _item(db, source, item_id)
    if item is None:
        if not author_id or value == 0:
            return False
        item = ReputationItem(source=source, item_id=item_id, kind=kind, author_id=author_id, group_id=group_id,
                              anonymous=bool(anonymous))
        db.add(item)
        db.flush()
    elif anonymous:
        item.anonymous = True  # never flips back: once anonymous, always anonymous
    vote = db.execute(select(ReputationVote).where(ReputationVote.item_ref == item.id,
                                                   ReputationVote.voter_id == voter_id)).scalar_one_or_none()
    old = vote.value if vote else 0
    if old == value:
        return False
    if vote is None:
        vote = ReputationVote(item_ref=item.id, voter_id=voter_id, author_id=item.author_id, value=0, counted=False)
        db.add(vote)
    if old == 0:  # a fresh vote is judged now; a flip keeps the earlier judgement (no farming by flipping)
        vote.counted = _voter_counts(db, db.get(User, voter_id), item.author_id, item.group_id)
        vote.cast_at = utcnow()
    if vote.counted:
        item.net += value - old
    vote.value = value
    db.flush()
    return bool(vote.counted)


def set_removed(db: Session, source: str, item_id: str, removed: bool) -> str | None:
    """A moderator removed (or restored) the item. Returns the author id when something changed."""
    item = _item(db, source, item_id)
    if item is None or item.removed == removed:
        return None
    item.removed = removed
    db.flush()
    return item.author_id


def breakdown(db: Session, user_id: str, since: datetime | None = None) -> dict[str, int]:
    """{"post": n, "comment": n} Radiants from votes. `since` counts only votes cast since then."""
    c = cfg()
    out = {k: 0 for k in KINDS}
    q = select(ReputationItem).where(ReputationItem.author_id == user_id, ReputationItem.removed.is_(False))
    if not c.get("anonymous_items_earn", False):
        q = q.where(ReputationItem.anonymous.is_(False))
    items = db.execute(q).scalars().all()
    if not items:
        return out
    disabled = {i.group_id for i in items if i.group_id and not _group_on(db, i.group_id)}
    nets: dict[str, int] = {i.id: i.net for i in items}
    if since is not None:
        nets = {i.id: 0 for i in items}
        for ref, total in db.execute(select(ReputationVote.item_ref, func.sum(ReputationVote.value)).where(
                ReputationVote.item_ref.in_(list(nets)), ReputationVote.counted.is_(True),
                ReputationVote.cast_at >= since).group_by(ReputationVote.item_ref)).all():
            nets[ref] = int(total or 0)
    for i in items:
        if i.group_id in disabled:
            continue
        out[i.kind] += item_radiants(nets[i.id])
    floor = int(c.get("kind_floor", -100))
    return {k: max(v, floor) for k, v in out.items()}


def _group_on(db: Session, group_id: str) -> bool:
    from . import service as svc

    return svc.recognition_enabled(db, group_id)


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    """Votes the member cast (what they voted, not who else did) and the scores of their own items."""
    votes = db.execute(select(ReputationVote, ReputationItem).join(ReputationItem, ReputationItem.id == ReputationVote.item_ref)
                       .where(ReputationVote.voter_id == user_id, ReputationVote.value != 0)).all()
    mine = db.execute(select(ReputationItem).where(ReputationItem.author_id == user_id)).scalars().all()
    return {"votes_cast": [{"source": i.source, "item_id": i.item_id, "value": v.value} for v, i in votes],
            "items": [{"source": i.source, "item_id": i.item_id, "kind": i.kind, "net": i.net, "removed": i.removed}
                      for i in mine]}


def delete_user_data(db: Session, user_id: str) -> int:
    """Erasure: the member's items and every vote on them, and the votes they cast (scores they touched drop)."""
    n = 0
    for v in db.execute(select(ReputationVote).where(ReputationVote.voter_id == user_id)).scalars().all():
        item = db.get(ReputationItem, v.item_ref)
        if item is not None and v.counted:
            item.net -= v.value
        db.delete(v)
        n += 1
    for item in db.execute(select(ReputationItem).where(ReputationItem.author_id == user_id)).scalars().all():
        for v in db.execute(select(ReputationVote).where(ReputationVote.item_ref == item.id)).scalars().all():
            db.delete(v)
            n += 1
        db.delete(item)
        n += 1
    db.flush()
    return n
