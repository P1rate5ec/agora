"""The "network" ranker: the default since 2026-12-23. `AGORA_MATCHING_RANKER=classic` goes back to the classic score.

Why it exists (measured 2026-12-11, docs/matching-redesign.md): on the held-out first-time co-author test the classic
ranking puts 20.9% of real future collaborators in the top 10; shared co-authors, which the classic score nearly
ignores, lift that to about 33%. Three causes, each addressed here:

1. Retrieval: classic only ever scores the `limit*5+10` nearest vectors, so a person with four shared co-authors but
   different wording is never looked at. Here two shelves bring their own candidates: everyone who shares a
   co-author with the viewer, and the nearest vectors (up to `service.MAX_POOL`).
2. Scoring: classic adds fixed bonuses to a raw cosine, so one model's number scale decides the order. Here every
   signal is standardised over the people this viewer could be shown (rank-like, model-independent), then mixed.
3. Cross-field: classic boosts every pair without a common field label. Here there is no such bonus; variety comes
   from places in the list: `NETWORK_SHARE` of it from the network shelf, the rest from the text shelf, and one
   place in five kept for someone from another field (crossfield.py).

Shared co-authors are weighted Adamic/Adar style: a shared co-author that few members have counts more than one
that many have (1 / log(1 + members who list that co-author)).

Goals: overlapping "peer" goals (collaborator, co-author, study group) are compatible with each other; classic
treats each as its own island, so a member who ticks only "collaborator" never sees one who ticks only "co-author".

Card shelves: `periphery_contact` (picked for shared co-authors) and `same_shelf` (picked for similar work).
A viewer who may see nothing of a person gets `same_shelf` whatever the reason (the label is a statement about the
person's publication record, so it fails closed like the "you share N co-authors" line; audit N4).

Fail-safe rule (audit P2-4; the "set aside colleagues" rule is what makes this ranker better than classic, so it
never runs without it):
- Viewer: the network signal is used only for a viewer with a KNOWN author identity, i.e. `identity_keys` is not
  empty AND integrations could answer (`deps.own_author_keys` is not None). Otherwise that viewer gets the classic
  ranking (`service.classic_suggestions`) and a count is logged (no ids, no names).
- Candidate: a person goes on the network shelf (`periphery_contact`), and their co-author signal counts, only when
  they too have a known author identity, none of their keys is in the viewer's record, none of the viewer's keys is
  in theirs, AND the viewer may see something of their profile. Everyone else is ranked on text alone (`same_shelf`).

Scores and positions (audit P2-5): the card `score` is `ranking.display_score` of the text similarity (never the
fused network number), and a person the viewer may see nothing of is never retrieved, ranked or placed through
co-authors (nor offered as a `known_colleague`), so neither the score nor the slot reveals shared co-authors.

People the viewer has already published with (`known_colleague`): on a new server nobody is connected yet, and
measured on the test data about half of a member's top ten were existing co-authors. They are recognised from the
viewer's own known author keys (sign-in ORCID iD, connected accounts; never the guessing heuristic), kept out of
both shelves and out of the statistics, and only fill places that would otherwise stay empty.

Needs and offers on the card: classic says "they work with mouse model, which you asked about" when the viewer's
question was about a statistical model (any shared word counts). Here every word of the method must be in the
viewer's open questions.

Network candidates come from an indexed table (coauthor_index.py); `AGORA_MATCHING_COAUTHOR_INDEX=off` scans the
stored co-author lists instead (same answers, slow beyond a few thousand members).

One place in five goes to people with a need and offer fit (missing.py). Two further switches are off by default:
`AGORA_MATCHING_MUTUAL=on` mixes in the other person's view (mutual.py), `AGORA_MATCHING_EXPOSURE_CAP=<n>` makes a
person who was already in n lists this week wait behind the others (exposure.py). The "people you already publish with" list is colleagues.py.
"""
from __future__ import annotations

import logging
import math
import os
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.embeddings import tokenize

from . import (
    answers,
    coauthor_index,
    crossfield,
    evidence,
    exposure,
    missing,
    mutual,
    overlap,
    ranking,
    recognition,
    textsim,
)
from .models import Fingerprint

if TYPE_CHECKING:
    from agora.core.models import User

log = logging.getLogger("agora.matching")

MODE_ENV = "AGORA_MATCHING_RANKER"
FALLBACKS = {"no_identity": 0}  # process-wide count of viewers sent to the classic ranking (logged, no ids)
NETWORK_SHARE = 0.6  # share of the list taken from the network shelf when it has enough people
W_NETWORK = 1.0  # weights on standardised signals inside the network shelf
W_TEXT = 0.25
W_DISTANCE = 1.0  # weight of the "how far from your field" answer next to similarity (no answer: no effect)
PEER_GOALS = ranking.PEER_GOALS


def enabled() -> bool:
    return os.environ.get(MODE_ENV, "").strip().lower() != "classic"  # the default since 2026-12-23


def goals_compatible(a: list[str], b: list[str]) -> bool:
    """Same as `ranking.goals_compatible` (peer goals moved there on 2026-12-17); kept for callers."""
    return ranking.goals_compatible(a, b)


def pair_allowed(viewer: Fingerprint, other: Fingerprint) -> bool:
    return goals_compatible(viewer.goals or [], other.goals or []) and ranking.languages_compatible(
        viewer.languages or [], other.languages or [])


def complement_items(viewer: Fingerprint, other: Fingerprint) -> list[str]:
    """The other person's methods that the viewer's open questions mention in full (every word of the method)."""
    needs = set(viewer.needs or [])
    own = set(viewer.methods or [])
    out = []
    for m in other.methods or []:
        words = set(tokenize(m))
        if words and words <= needs and m not in own:
            out.append(m)
    return out


def identity_keys(db: Session, user_id: str, orcid: str | None) -> set[str]:
    """The member's own author keys that are KNOWN (connected accounts, sign-in ORCID iD), normalised. The
    `fingerprint.own_keys` heuristic is left out on purpose: it can take a frequent co-author for the member, and
    everyone who lists that co-author would then be treated as an existing colleague."""
    from . import deps

    return _known_keys(deps.own_author_keys(db, user_id), orcid)


def _known_keys(known: set[str] | None, orcid: str | None) -> set[str]:
    from .fingerprint import _key

    return {_key(k) for k in [*(known or ()), orcid or ""] if str(k).strip()}


def viewer_identity(db: Session, user_id: str, orcid: str | None) -> set[str]:
    """The viewer's known author keys, or an empty set when they are unknown. Unknown includes integrations not
    answering (None): then connected-account keys may be missing and colleagues could pass as new contacts."""
    from . import deps

    if deps.own_author_keys(db, user_id) is None:
        return set()
    return identity_keys(db, user_id, orcid)


def _count_fallback() -> None:
    FALLBACKS["no_identity"] += 1
    log.info("matching: network ranker fell back to classic (viewer without known author identity; total %d)",
             FALLBACKS["no_identity"])


def network_candidates(db: Session, viewer: Fingerprint, excluded: set[str],
                       own: set[str] | None = None) -> tuple[dict[str, float], dict[str, int], set[str]]:
    """Members who share at least one co-author with the viewer -> Adamic/Adar score; how many members list each
    of the viewer's co-authors; and the members whose co-author list holds one of the viewer's `own` keys (people
    the viewer has published with). One scan of the stored co-author lists (scale note in the module docstring)."""
    from .fingerprint import _key

    mine = set(viewer.coauthors or [])
    own = own or set()
    if not mine and not own:
        return {}, {}, set()
    holders: dict[str, list[str]] = {}
    colleagues: set[str] = set()
    rows = db.execute(select(Fingerprint.user_id, Fingerprint.coauthors).where(Fingerprint.user_id != viewer.user_id))
    for user_id, coauthors in rows:
        for key in mine.intersection(coauthors or ()):
            holders.setdefault(key, []).append(user_id)
        if own and any(_key(k) in own for k in coauthors or ()):
            colleagues.add(user_id)
    # Members who list the key, the viewer included (so the weight is finite when one other member shares it).
    degree = {key: len(ids) + 1 for key, ids in holders.items()}
    scores: dict[str, float] = {}
    for key, ids in holders.items():
        weight = 1.0 / math.log(1.0 + degree[key])
        for user_id in ids:
            if user_id not in excluded:
                scores[user_id] = scores.get(user_id, 0.0) + weight
    return scores, degree, colleagues - excluded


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


def _is_shown(visible: dict | None) -> bool:
    return ranking.is_shown(visible)


@dataclass
class Shelves:
    """The people for one list and what the cards need. `pool`: how many people were ranked for the viewer."""

    viewer: Fingerprint
    picks: list[tuple[str, str]]  # (user_id, shelf) in display order
    ranked: dict[str, tuple[Fingerprint, User, float]]
    pool: int
    networkable: Callable[[str], bool]
    is_shown: Callable[[str], bool]
    seen_as: dict[str, dict | None]  # each pick's profile as the viewer may see it


def suggestions(db: Session, user_id: str, limit: int = 10) -> list[dict]:
    from . import service  # lazy: service imports this module

    got = shelves(db, user_id, limit)
    return service.classic_suggestions(db, user_id, limit) if got is None else _cards(db, user_id, got)


def shelves(db: Session, user_id: str, limit: int, count: bool = True) -> Shelves | None:
    """Who goes in the list, in order; None: this viewer gets the classic ranking (which also answers "nobody" for a
    viewer with nothing to match on). `count`: add a missing identity to FALLBACKS (a list is being shown)."""
    from . import deps, service  # lazy: service imports this module
    from .fingerprint import _key, current

    viewer = current(db, user_id)
    if viewer is None or not (textsim.own_vector(viewer) or viewer.coauthors):
        return None
    hidden = recognition.opted_out_ids(db)  # recognition.py: no co-author signal or label, in either direction
    if user_id in hidden:
        return None
    me = service._active_humans(db, [user_id]).get(user_id)
    own = viewer_identity(db, user_id, me.orcid if me is not None else None)
    if not own:
        if count:
            _count_fallback()
        return None  # fail safe (module docstring, audit P2-4)
    excluded = service.excluded_ids(db, user_id)
    find = coauthor_index.candidates if coauthor_index.enabled() else network_candidates
    aa, _, colleagues = find(db, viewer, excluded, own)
    aa, colleagues = {u: v for u, v in aa.items() if u not in hidden}, colleagues - hidden
    wrote_with = {_key(k) for k in viewer.coauthors or []}  # the other direction: their keys in my record
    users: dict[str, User] = {}
    verdict: dict[str, bool] = {}
    shown: dict[str, bool] = {}
    seen_as: dict[str, dict | None] = {}
    author_keys: dict[str, set[str] | None] = {}

    def is_shown(uid: str) -> bool:
        if uid not in shown:
            look_up([uid])
        return shown[uid]

    def look_up(uids: list[str]) -> None:
        """What `is_shown` and `networkable` ask about each person, for many at once (no query per person)."""
        new = {u for u in uids if u not in shown}
        if not new:
            return
        seen_as.update(deps.visible_profiles(db, new, user_id))
        author_keys.update(deps.own_author_keys_many(db, new))
        shown.update({u: _is_shown(seen_as.get(u)) for u in new})

    def networkable(uid: str) -> bool:
        """May this person's co-author signal count and put them on the network shelf? (module docstring)"""
        if uid in hidden:
            return False
        if uid not in verdict:
            u = users.get(uid) or service._active_humans(db, [uid]).get(uid)
            is_shown(uid)  # loads this person's keys when nobody has asked yet
            keys = _known_keys(author_keys.get(uid), u.orcid) if u is not None else set()
            if keys & wrote_with:
                colleagues.add(uid)  # they are in the viewer's own record: an existing colleague
            verdict[uid] = bool(keys) and uid not in colleagues and is_shown(uid)
        return verdict[uid]

    # Candidate pool: the strongest network links that may count (at most half the pool when there is a vector, so
    # the text shelf always has people of its own), plus the nearest vectors up to MAX_POOL people in total.
    # Existing colleagues take no place in it.
    pool: dict[str, tuple[Fingerprint, float]] = {}

    def load(ids: list[str]) -> None:
        for fp in db.execute(select(Fingerprint).where(Fingerprint.user_id.in_(ids))).scalars():
            pool[fp.user_id] = (fp, textsim.viewer_cosine(viewer, fp))

    cap = service.MAX_POOL // 2 if textsim.own_vector(viewer) else service.MAX_POOL
    fresh = sorted((u for u in aa if u not in colleagues), key=lambda u: (-aa[u], u))[:cap * 2]
    users.update(service._active_humans(db, fresh))
    look_up([u for u in fresh if u in users])
    load([u for u in fresh if networkable(u)][:cap])
    room = service.MAX_POOL - len(pool)
    if (mine := textsim.own_vector(viewer)) and room > 0:
        near = textsim.nearest(db, mine, k=room, version=viewer.index_version,
                               where=[Fingerprint.user_id.not_in(excluded | colleagues | set(pool))])
        for fp, sim in near:
            pool[fp.user_id] = (fp, float(sim))

    # Cheap rules first (active human, goals, languages): they define the pool the signals are standardised over.
    users.update(service._active_humans(db, [u for u in pool if u not in users]))
    colleagues |= {uid for uid, u in users.items() if u.orcid and uid not in hidden and _key(u.orcid) in wrote_with}
    look_up([u for u in pool if aa.get(u, 0.0) > 0.0 and u in users])
    net = {uid: aa[uid] for uid in pool if aa.get(uid, 0.0) > 0.0 and uid in users and networkable(uid)}
    ranked: dict[str, tuple[Fingerprint, User, float]] = {
        uid: (other, users[uid], sim) for uid, (other, sim) in pool.items()
        if uid in users and uid not in colleagues and pair_allowed(viewer, other)}
    n_ranked = len(ranked)
    z_sim = _standardise({uid: sim for uid, (_, _, sim) in ranked.items()})
    z_net = _standardise({uid: net.get(uid, 0.0) for uid in ranked})
    distance = answers.distance_of(db, user_id)
    pull = ranking.DISTANCE_PULL.get(distance, 0.0)
    if pull:  # the viewer said how far from their field they want to look (answers.py)
        far = _standardise({uid: ranking.cross_field(viewer, other) for uid, (other, _, _) in ranked.items()})
        z_text = {uid: z_sim[uid] + W_DISTANCE * pull * far[uid] for uid in ranked}
    else:
        z_text = z_sim
    fused = {uid: W_NETWORK * z_net[uid] + W_TEXT * z_text[uid] for uid in ranked}
    network_shelf = sorted((u for u in ranked if u in net), key=lambda u: (-fused[u], u))
    text_shelf = sorted(ranked, key=lambda u: (-z_text[u], u))

    if mutual.enabled():  # the other person's view re-orders the head of each shelf (mutual.py)
        network_shelf, text_shelf = mutual.rerank(db, user_id, network_shelf, text_shelf, net,
                                                  {uid: row[0] for uid, row in ranked.items()})
    reach: dict[str, bool] = {}
    rules = service.PairRules(db, user_id, set(ranked) | colleagues)  # one batch: blocks, open requests, age class

    def reachable(uid: str) -> bool:
        """Per-pair rules: blocked by either side, pending request, younger-member rule."""
        if uid not in reach:
            reach[uid] = rules.ok(uid)
        return reach[uid]

    waiting = exposure.over_cap(db, list(ranked))  # already in many lists this week: behind the others (exposure.py)
    picks = interleave(network_shelf, text_shelf, limit, allowed=lambda u: u not in waiting and reachable(u))
    if waiting and len(picks) < limit:  # never removed: they fill the places nobody else can
        taken = {uid for uid, _ in picks}
        picks += interleave([u for u in network_shelf if u in waiting and u not in taken],
                            [u for u in text_shelf if u in waiting and u not in taken], limit - len(picks),
                            allowed=reachable)
    if missing.enabled():  # one place in five for people with a need and offer fit (missing.py)
        pool = {uid: row[0] for uid, row in ranked.items()}
        fit = missing.shelf(viewer, pool, z_sim, answers.given(db, [viewer.user_id, *pool]))
        picks = missing.place(picks, fit, limit, reachable)
    if crossfield.wanted(distance):  # one place in five for someone from another field (crossfield.py)
        floor = ranking.sim_floor()
        other_field = {uid for uid, (fp, _, sim) in ranked.items()
                       if ranking.cross_field(viewer, fp) >= crossfield.OTHER_FIELD and ranking.calibrate(sim, floor) > 0.0}
        far = [(uid, "same_shelf") for uid in sorted(other_field, key=lambda u: (-ranked[u][2], u))]
        known = dict(picks)  # someone who moves up keeps the shelf they were on
        picks = crossfield.place(picks, [(u, known.get(u, s)) for u, s in far if u in known or u not in waiting], limit,
                                 lambda p: p[0] in other_field, lambda p: reachable(p[0]))

    if len(picks) < limit and colleagues:
        # Places nobody else can fill go to people the viewer already publishes with (strongest record first), and
        # only to those the viewer may see something of (a hidden profile is never linked to the viewer; P2-5).
        order = sorted(colleagues - excluded, key=lambda u: (-aa.get(u, 0.0), u))[:service.MAX_POOL]
        load([u for u in order if u not in pool])
        users.update(service._active_humans(db, [u for u in order if u not in users]))
        look_up([u for u in order if u in users])
        for uid in order:
            if len(picks) >= limit:
                break
            if (uid in pool and uid in users and pair_allowed(viewer, pool[uid][0]) and is_shown(uid)
                    and reachable(uid)):
                ranked[uid] = (pool[uid][0], users[uid], pool[uid][1])
                picks.append((uid, "known_colleague"))
    look_up([uid for uid, _ in picks])
    return Shelves(viewer, picks, ranked, n_ranked, networkable, is_shown, seen_as)


def _cards(db: Session, user_id: str, got: Shelves) -> list[dict]:
    from . import service

    viewer = got.viewer
    w = ranking.get_weights(db)
    cards = []
    common = overlap.shared(db, viewer, [got.ranked[uid][0] for uid, _ in got.picks])
    given = answers.given(db, [user_id, *(uid for uid, _ in got.picks)]) if evidence.enabled() else None
    for uid, shelf in got.picks:
        other, user, sim = got.ranked[uid]
        feats = ranking.features(viewer, other, sim)
        feats["_complement"] = complement_items(viewer, other)  # whole method names only (module docstring)
        if shelf != "known_colleague" and not got.networkable(uid):
            # The ranker did not count this person's co-authors (no known author identity, or nothing shown): the
            # card must not claim "you share N co-authors" either (they could be one of those co-authors).
            feats["_n_coauthors"] = 0
        card = service.card(db, viewer, other, user, feats, ranking.score(feats, w), got.seen_as.get(uid), common.get(uid, {}),
                            given)  # score: text only (P2-5)
        # The shelf says something about the person's publication record: name it only to a viewer who may see them.
        card["shelf"] = shelf if got.is_shown(uid) else "same_shelf"
        cards.append(card)
    exposure.record(db, user_id, [uid for uid, shelf in got.picks if shelf != "known_colleague"])
    return cards
