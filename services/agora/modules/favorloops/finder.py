"""The nightly run: tidy old loops, then find new ones among open offers and needs."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.ids import utcnow

from . import graph, loops
from .items import aware
from .models import FLItem, FLLeg, FLLoop, FLMember
from .views import PROPOSAL_TTL_DAYS, overdue

ROUNDS = 4  # later rounds re-pair people whose best partners were taken


def tidy(db: Session, now: datetime) -> None:
    """Expire what ran out, and cancel open loops whose members may no longer meet (catches anything missed
    while the feature was off)."""
    open_loops = db.scalars(select(FLLoop).where(FLLoop.status.in_(("proposed", "active")))).all()
    for seen in open_loops:
        late = overdue(seen, now)
        if not late and loops.all_may_meet(db, [m.user_id for m in loops.members_of(db, seen.id)]):
            continue
        # Lock only what has to change, so members answering other loops never wait for this run.
        loop = loops.lock(db, seen.id)
        if loop is None or loop.status not in ("proposed", "active"):
            continue
        if overdue(loop, now):
            loops.expire_loop(db, loop)
        else:
            loops.cancel(db, loop, "cancelled", "A favor loop was cancelled", "It can no longer go ahead.")


def refused_pairings(db: Session) -> frozenset[tuple[str, str]]:
    """(offer, need) pairings not to propose again: the ones a person turned down, never answered, or marked as
    not happening. Listing the thing again as a new item makes it eligible again."""
    open_items = select(FLItem.id).where(FLItem.status == "open")
    legs = db.execute(select(FLLeg).where(FLLeg.offer_id.in_(open_items), FLLeg.need_id.in_(open_items))).scalars().all()
    loop_ids = {lg.loop_id for lg in legs}
    rows = db.execute(select(FLLoop.id, FLLoop.status, FLLoop.activated_at).where(FLLoop.id.in_(loop_ids))).all()
    status = {r[0]: r[1] for r in rows}
    started = {r[0] for r in rows if r[2] is not None}
    answers = {(m.loop_id, m.user_id): m.accepted for m in
               db.execute(select(FLMember).where(FLMember.loop_id.in_(loop_ids))).scalars()}
    out: set[tuple[str, str]] = set()
    for lg in legs:
        people = [answers.get((lg.loop_id, u)) for u in (lg.giver_id, lg.receiver_id)]
        how = status.get(lg.loop_id)
        refused = (how == "declined" and False in people) or (how == "expired" and any(a is not True for a in people))
        if refused or (lg.loop_id in started and lg.status == "failed"):
            out.add((lg.offer_id, lg.need_id))
    return frozenset(out)


def _node(i: FLItem) -> graph.Node:
    return graph.Node(i.id, i.user_id, i.category, frozenset(i.tags or []), i.hours, i.band, i.region, i.remote_ok,
                      tuple(i.embedding) if i.embedding is not None else ())


class _Pairs:
    """`may_reach` for many pairs: one block lookup per person, the age rule only where it can apply."""

    def __init__(self, db: Session, user_ids: set[str]):
        from agora.modules.moderation import api as mod

        self.db, self.mod = db, mod
        self.minors = mod.minor_ids(db, user_ids)
        self.blocks: dict[str, set[str]] = {}

    def forbidden(self, a: str, b: str) -> bool:
        if a not in self.blocks:
            self.blocks[a] = set(self.mod.blocked_ids(self.db, a))
        if b in self.blocks[a]:
            return True
        return (a in self.minors) != (b in self.minors) and not self.mod.teen_pair_allowed(self.db, a, b)


def _claim(db: Session, item_ids: list[str]) -> bool:
    """Reserve all of a loop's items, or none (another run or the owner got there first)."""
    with db.begin_nested() as savepoint:
        res = db.execute(update(FLItem).where(FLItem.id.in_(item_ids), FLItem.status == "open")
                         .values(status="reserved").execution_options(synchronize_session="fetch"))
        if res.rowcount != len(item_ids):
            savepoint.rollback()
            return False
    return True


def _propose(db: Session, lp: graph.Loop, run_key: str, now: datetime) -> str | None:
    if not _claim(db, [x for e in lp.edges for x in (e.offer, e.need)]):
        return None
    loop = FLLoop(size=len(lp.edges), score=round(lp.score, 4), run_key=run_key, created_at=now)
    db.add(loop)
    db.flush()
    for e in lp.edges:
        db.add(FLMember(loop_id=loop.id, user_id=e.giver))
        db.add(FLLeg(loop_id=loop.id, giver_id=e.giver, receiver_id=e.receiver, offer_id=e.offer, need_id=e.need))
    db.flush()
    days = PROPOSAL_TTL_DAYS
    end = aware(loop.created_at) + timedelta(days=days)
    until = f"{end.day} {end:%B}"
    loops.tell(db, lp.users, "proposed", "A favor loop is proposed for you",
               f"Answer by {until}. Nothing happens unless everyone accepts.", loop.id)
    events.publish(db, "favorloops.proposed", {"loop_id": loop.id, "size": loop.size})
    return loop.id


def find_loops(db: Session, now: datetime | None = None) -> list[str]:
    """Returns the ids of the loops proposed."""
    from agora.modules.moderation import api as mod

    now = now or utcnow()
    tidy(db, now)
    db.flush()
    items = db.execute(select(FLItem).where(FLItem.status == "open").order_by(FLItem.id)
                       .execution_options(populate_existing=True)).scalars().all()
    reachable = mod.reachable_ids(db, {i.user_id for i in items})
    items = [i for i in items if i.user_id in reachable and (not i.expires_at or aware(i.expires_at) > now)]
    offers = [_node(i) for i in items if i.kind == "offer"]
    needs = [_node(i) for i in items if i.kind == "need"]
    pairs = _Pairs(db, {i.user_id for i in items})
    skip = refused_pairings(db)
    run_key = now.strftime("%Y%m%dT%H%M%S")
    created: list[str] = []
    for _ in range(ROUNDS):
        edges = graph.build_edges(offers, needs, pairs.forbidden, skip)
        found = graph.select_loops(edges, pairs.forbidden)
        if not found:
            break
        taken: set[str] = set()
        for lp in found:
            loop_id = _propose(db, lp, run_key, now)
            if loop_id:
                created.append(loop_id)
            taken.update(lp.users)
        offers = [n for n in offers if n.user_id not in taken]
        needs = [n for n in needs if n.user_id not in taken]
    return created
