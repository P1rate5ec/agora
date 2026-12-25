"""The no-names search and its defences against probing.

A searcher learns only coarse descriptors. Against enumeration: humans only, a daily search limit, few results per
search, and a weekly limit on how many different datasets one person is ever shown. Order carries no score."""
from __future__ import annotations

import hashlib
import re
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups as core_groups
from agora.core.db import cosine
from agora.core.embeddings import embed_one
from agora.core.errors import Forbidden
from agora.core.ids import utcnow
from agora.core.models import Group, User
from agora.modules.moderation import api as moderation

from .cards import NOT_HOLDERS, descriptor
from .models import DataCard, DataHit, DataSearch

SEARCHES_PER_DAY = 10
MIN_SIMILARITY = 0.2
MAX_RESULTS = 10
NEW_DATASETS_PER_WEEK = 30
_WORD = re.compile(r"\w+")


def _words(text: str) -> set[str]:
    return set(_WORD.findall((text or "").casefold()))


def group_is_hidden(db: Session, group_id: str, user_id: str) -> bool:
    """Not findable by this person: their own group, a group with a block either way, or nobody left to answer."""
    members = core_groups.member_ids(db, group_id, humans_only=True)
    if user_id in members or set(members) & set(moderation.blocked_ids(db, user_id)):
        return True
    return not moderation.reachable_ids(db, members)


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
    want_modality, want_organism = _words(modality or ""), _words(organism or "")
    hidden: dict[str, bool] = {}
    scored: list[tuple[float, str, DataCard]] = []
    stmt = (select(DataCard).join(Group, Group.id == DataCard.group_id)
            .where(DataCard.active.is_(True), Group.status == "open", Group.kind.not_in(NOT_HOLDERS)))
    for c in db.execute(stmt).scalars():
        if c.group_id not in hidden:
            hidden[c.group_id] = group_is_hidden(db, c.group_id, user_id)
        if hidden[c.group_id] or c.vector is None:
            continue
        # whole words only: a filter of "a" or "mo" must not sweep up half the catalogue
        if not want_modality <= _words(c.modality) or not want_organism <= _words(c.organism):
            continue
        sim = cosine(qvec, c.vector)
        if sim >= MIN_SIMILARITY:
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
