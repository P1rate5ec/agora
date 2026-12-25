"""The no-names search and its defences against probing.

A searcher learns only coarse descriptors. Against enumeration: humans only, a daily search limit, few results per
search, and a weekly limit on how many different datasets one person is ever shown. Order carries no score. Blocks do
not change results: a dataset that disappears after blocking someone would say whose it is (service.request handles them)."""
from __future__ import annotations

import hashlib
import re
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups as core_groups
from agora.core.db import nearest
from agora.core.embeddings import embed_one
from agora.core.errors import Forbidden
from agora.core.ids import utcnow
from agora.core.models import Group, GroupMember, User
from agora.modules.moderation import api as moderation

from .cards import NOT_HOLDERS, descriptor, model_key, refresh_vectors
from .models import DataCard, DataHit, DataSearch

SEARCHES_PER_DAY = 10
MIN_SIMILARITY = 0.2
MAX_RESULTS = 10
NEW_DATASETS_PER_WEEK = 30
CANDIDATES = 300  # the closest cards looked at per search
_WORD = re.compile(r"\w+")


def _words(text: str) -> set[str]:
    return set(_WORD.findall((text or "").casefold()))


def blocked_from(db: Session, group_id: str, user_id: str) -> bool:
    """A block either way between this person and anyone in the group. Only for deciding whether to deliver, never for
    what the person is shown."""
    return bool(set(core_groups.member_ids(db, group_id, humans_only=True)) & set(moderation.blocked_ids(db, user_id)))


def _answering(db: Session, group_ids: set[str]) -> set[str]:
    """The groups with somebody left who could answer."""
    rows = db.execute(select(GroupMember.group_id, GroupMember.user_id).join(User, User.id == GroupMember.user_id).where(
        GroupMember.group_id.in_(group_ids), GroupMember.left_at.is_(None), User.is_agent.is_(False))).all()
    ok = moderation.reachable_ids(db, {u for _, u in rows})
    return {g for g, u in rows if u in ok}


def _candidates(db: Session, user_id: str, qvec: list[float], modality: set[str], organism: set[str]
                ) -> list[tuple[DataCard, float]]:
    """The closest cards of open groups the person is not in. A fixed number of queries whatever the catalogue size."""
    mine = select(GroupMember.group_id).where(GroupMember.user_id == user_id, GroupMember.left_at.is_(None))
    holders = select(Group.id).where(Group.status == "open", Group.kind.not_in(NOT_HOLDERS))
    where = [DataCard.active.is_(True), DataCard.vector_key.like(f"{model_key()}:%"),
             DataCard.group_id.in_(holders), DataCard.group_id.not_in(mine)]
    # a coarse filter in the database; whole words are checked below
    where += [DataCard.modality.icontains(w, autoescape=True) for w in modality if w.isascii()]
    where += [DataCard.organism.icontains(w, autoescape=True) for w in organism if w.isascii()]
    rows = nearest(db, DataCard, DataCard.vector, qvec, k=CANDIDATES, where=where)
    # whole words only: a filter of "a" or "mo" must not sweep up half the catalogue
    rows = [(c, sim) for c, sim in rows if round(sim, 6) >= MIN_SIMILARITY  # the database and Python differ in the last digits
            and modality <= _words(c.modality) and organism <= _words(c.organism)]
    ok = _answering(db, {c.group_id for c, _ in rows})
    return [(c, sim) for c, sim in rows if c.group_id in ok]


def _seen_this_week(db: Session, user_id: str) -> set[str]:
    since = utcnow() - timedelta(days=7)
    return set(db.execute(select(DataHit.card_id).join(DataSearch, DataSearch.id == DataHit.search_id)
                          .where(DataHit.searcher_id == user_id, DataSearch.created_at >= since)).scalars())


def search(db: Session, user_id: str, text: str, modality: str | None = None, organism: str | None = None) -> dict:
    user = db.get(User, user_id)
    if user is None or user.is_agent or not moderation.is_reachable(db, user_id):
        raise Forbidden("only members can search for data")
    if not moderation.allow_action(db, user_id, "datafinder.search", SEARCHES_PER_DAY, 86400):
        raise HTTPException(status_code=429, detail=f"at most {SEARCHES_PER_DAY} searches per day")
    seen = _seen_this_week(db, user_id)
    s = DataSearch(searcher_id=user_id, query=text.strip()[:2000])
    db.add(s)
    db.flush()
    qvec = embed_one(" ".join(filter(None, [text, modality, organism])))
    refresh_vectors(db)
    scored: list[tuple[float, str, DataCard]] = []
    for c, sim in _candidates(db, user_id, qvec, _words(modality or ""), _words(organism or "")):
        order = hashlib.sha256(f"{user_id}:{c.id}".encode()).hexdigest()
        scored.append((-round(sim, 1), order, c))
    scored.sort(key=lambda p: (p[0], p[1]))
    budget = max(0, NEW_DATASETS_PER_WEEK - len(seen))
    results, limited = [], False
    for _, _, c in scored:
        if len(results) >= MAX_RESULTS:
            break
        if c.id not in seen:
            if budget <= 0:
                limited = True
                continue
            budget -= 1
        hit = DataHit(search_id=s.id, searcher_id=user_id, card_id=c.id)
        db.add(hit)
        db.flush()
        results.append({"ref": hit.id, **descriptor(c)})  # no group, no card id, no score
    return {"search_id": s.id, "count": len(results), "datasets": results, "limited": limited,
            "note": "Groups are not named. Send a request; each group decides whether to reveal itself."}
