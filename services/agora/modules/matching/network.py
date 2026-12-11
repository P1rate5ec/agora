"""The "network" ranker: an alternative to the classic score, OFF unless `AGORA_MATCHING_RANKER=network`.

Why it exists (measured 2026-12-11, docs/matching-redesign.md): on the held-out first-time co-author test the classic
ranking puts 20.9% of real future collaborators in the top 10; shared co-authors, which the classic score nearly
ignores, lift that to about 33%. Three causes, each addressed here:

1. Retrieval: classic only ever scores the `limit*5+10` nearest vectors, so a person with four shared co-authors but
   different wording is never looked at. Here two shelves bring their own candidates: everyone who shares a
   co-author with the viewer, and the nearest vectors (up to `service.MAX_POOL`).
2. Scoring: classic adds fixed bonuses to a raw cosine, so one model's number scale decides the order. Here every
   signal is standardised over the people this viewer could be shown (rank-like, model-independent), then mixed.
3. Cross-field: classic boosts every pair without a common field label. Here there is no such bonus; variety comes
   from list slots (`NETWORK_SHARE` of the list from the network shelf, the rest from the text shelf).

Shared co-authors are weighted Adamic/Adar style: a shared co-author that few members have counts more than one
that many have (1 / log(1 + members who list that co-author)).

Goals: overlapping "peer" goals (collaborator, co-author, study group) are compatible with each other; classic
treats each as its own island, so a member who ticks only "collaborator" never sees one who ticks only "co-author".

Card shelves: `periphery_contact` (picked for shared co-authors) and `same_shelf` (picked for similar work).

Scale note: network candidates come from one scan over the stored co-author lists (no index table yet). That is
fine for thousands of members; before tens of thousands it needs a `(user_id, coauthor_key)` table with an index.
"""
from __future__ import annotations

import math
import os
from collections import deque
from collections.abc import Callable
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.db import cosine, nearest

from . import ranking
from .models import Fingerprint

if TYPE_CHECKING:
    from agora.core.models import User

MODE_ENV = "AGORA_MATCHING_RANKER"
NETWORK_SHARE = 0.6  # share of the list taken from the network shelf when it has enough people
W_NETWORK = 1.0  # weights on standardised signals inside the network shelf
W_TEXT = 0.25
PEER_GOALS = frozenset({"collaborator", "co-author", "study group"})


def enabled() -> bool:
    return os.environ.get(MODE_ENV, "classic").strip().lower() == "network"


def goals_compatible(a: list[str], b: list[str]) -> bool:
    """Like `ranking.goals_compatible`, plus: any two peer goals fit each other."""
    if not a or not b:
        return True
    if set(a) & PEER_GOALS and set(b) & PEER_GOALS:
        return True
    return ranking.goals_compatible(a, b)


def pair_allowed(viewer: Fingerprint, other: Fingerprint) -> bool:
    return goals_compatible(viewer.goals or [], other.goals or []) and ranking.languages_compatible(
        viewer.languages or [], other.languages or [])


def network_candidates(db: Session, viewer: Fingerprint, excluded: set[str]) -> tuple[dict[str, float], dict[str, int]]:
    """Members who share at least one co-author with the viewer -> Adamic/Adar score; and how many members list each
    of the viewer's co-authors. One scan of the stored co-author lists (see the scale note in the module docstring)."""
    mine = set(viewer.coauthors or [])
    if not mine:
        return {}, {}
    holders: dict[str, list[str]] = {}
    rows = db.execute(select(Fingerprint.user_id, Fingerprint.coauthors).where(Fingerprint.user_id != viewer.user_id))
    for user_id, coauthors in rows:
        for key in mine.intersection(coauthors or ()):
            holders.setdefault(key, []).append(user_id)
    # Members who list the key, the viewer included (so the weight is finite when one other member shares it).
    degree = {key: len(ids) + 1 for key, ids in holders.items()}
    scores: dict[str, float] = {}
    for key, ids in holders.items():
        weight = 1.0 / math.log(1.0 + degree[key])
        for user_id in ids:
            if user_id not in excluded:
                scores[user_id] = scores.get(user_id, 0.0) + weight
    return scores, degree


def _standardise(values: dict[str, float]) -> dict[str, float]:
    """(x - mean) / std over the viewer's eligible pool; all zeros when there is no spread."""
    if not values:
        return {}
    xs = list(values.values())
    mean = sum(xs) / len(xs)
    std = math.sqrt(sum((x - mean) ** 2 for x in xs) / len(xs))
    if std == 0.0:
        return dict.fromkeys(values, 0.0)
    return {k: (v - mean) / std for k, v in values.items()}


def interleave(network: list[str], text: list[str], limit: int, share: float | None = None,
               allowed: Callable[[str], bool] | None = None) -> list[tuple[str, str]]:
    """Fill `limit` places from two ranked shelves: about `share` of them from the network shelf, spread through the
    list (not all on top), the rest from the text shelf; a shelf that runs out gives its places to the other.
    Returns (user_id, shelf) in display order; nobody appears twice. `allowed` is asked once per person, only when
    they are about to be placed (the per-pair rules cost a query each, so they run for as few people as possible)."""
    share = NETWORK_SHARE if share is None else share
    out: list[tuple[str, str]] = []
    used: set[str] = set()
    queues = {"periphery_contact": deque(network), "same_shelf": deque(text)}
    taken = {"periphery_contact": 0, "same_shelf": 0}

    verdict: dict[str, bool] = {}

    def ok(uid: str) -> bool:
        if allowed is None:
            return True
        if uid not in verdict:
            verdict[uid] = bool(allowed(uid))
        return verdict[uid]

    def pop(shelf: str) -> str | None:
        q = queues[shelf]
        while q:
            uid = q.popleft()
            if uid not in used and ok(uid):
                return uid
        return None

    while len(out) < limit:
        # The shelf that is furthest behind its share of the list so far goes next (network first on ties).
        n = len(out) + 1
        behind_network = share * n - taken["periphery_contact"]
        behind_text = (1.0 - share) * n - taken["same_shelf"]
        order = (("periphery_contact", "same_shelf") if behind_network >= behind_text
                 else ("same_shelf", "periphery_contact"))
        for shelf in order:
            uid = pop(shelf)
            if uid is not None:
                used.add(uid)
                taken[shelf] += 1
                out.append((uid, shelf))
                break
        else:
            break  # both shelves are empty
    return out


def suggestions(db: Session, user_id: str, limit: int = 10) -> list[dict]:
    from . import deps, service  # lazy: service imports this module
    from .fingerprint import get_fingerprint, refresh

    viewer = get_fingerprint(db, user_id) or refresh(db, user_id)
    if viewer is None or not (viewer.vector or viewer.coauthors):
        return []
    excluded = service.excluded_ids(db, user_id)
    aa, _ = network_candidates(db, viewer, excluded)

    # Candidate pool: the strongest network links (at most half the pool when there is a vector, so the text shelf
    # always has people of its own), plus the nearest vectors up to MAX_POOL people in total.
    pool: dict[str, tuple[Fingerprint, float]] = {}
    if aa:
        cap = service.MAX_POOL // 2 if viewer.vector else service.MAX_POOL
        ids = sorted(aa, key=lambda u: (-aa[u], u))[:cap]
        for fp in db.execute(select(Fingerprint).where(Fingerprint.user_id.in_(ids))).scalars():
            sim = cosine(viewer.vector, fp.vector) if viewer.vector and fp.vector else 0.0
            pool[fp.user_id] = (fp, float(sim))
    room = service.MAX_POOL - len(pool)
    if viewer.vector and room > 0:
        near = nearest(db, Fingerprint, Fingerprint.vector, viewer.vector, k=room,
                       where=[Fingerprint.user_id.not_in(excluded | set(pool))])
        for fp, sim in near:
            pool[fp.user_id] = (fp, float(sim))

    # Cheap rules first (active human, goals, languages): they define the pool the signals are standardised over.
    users = service._active_humans(db, list(pool))
    ranked: dict[str, tuple[Fingerprint, User, float]] = {
        uid: (other, users[uid], sim) for uid, (other, sim) in pool.items()
        if uid in users and pair_allowed(viewer, other)}
    if not ranked:
        return []
    z_sim = _standardise({uid: sim for uid, (_, _, sim) in ranked.items()})
    z_net = _standardise({uid: aa.get(uid, 0.0) for uid in ranked})
    fused = {uid: W_NETWORK * z_net[uid] + W_TEXT * z_sim[uid] for uid in ranked}
    network_shelf = sorted((u for u in ranked if aa.get(u, 0.0) > 0.0), key=lambda u: (-fused[u], u))
    text_shelf = sorted(ranked, key=lambda u: (-z_sim[u], u))

    def reachable(uid: str) -> bool:
        """Per-pair rules, one query each: blocked by the other side, pending request, younger-member rule."""
        if deps.is_blocked(db, user_id, uid) or deps.has_pending(db, user_id, uid):
            return False
        return bool(deps.teen_pair_allowed(db, user_id, uid))  # adults and younger members meet through groups

    picks = interleave(network_shelf, text_shelf, limit, allowed=reachable)

    w = ranking.get_weights(db)
    cards = []
    for uid, shelf in picks:
        other, user, sim = ranked[uid]
        feats = ranking.features(viewer, other, sim)
        card = service.card(db, viewer, other, user, feats, ranking.score(feats, w))
        card["score"] = round(fused[uid], 4)
        card["shelf"] = shelf
        cards.append(card)
    return cards
