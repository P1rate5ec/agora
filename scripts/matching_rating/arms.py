"""Who each arm would suggest to a rater, using the production matching code on the given profiles.

The same approach as `matching.evaluation.harness`: a private in-memory database, only the boundary `matching.deps`
is substituted, nothing is committed, nothing leaves the machine.

- current:  `matching.service.suggestions` with every AGORA_MATCHING_* switch unset (the defaults), top of a list of 10.
- words:    nearest people by the offline word embedder alone.
- coauthor: shared co-authors alone (Adamic/Adar, `matching.network.network_candidates`).
- random:   random people who share a field with the rater (anyone, when too few do).

All four draw from the same people: not the rater, not somebody they already publish with or listed in `knows`, and
allowed by the same goal and language rules.
"""
from __future__ import annotations

import contextlib
import os
import random
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from agora.core import db as core_db
from agora.core.config import get_settings
from agora.core.db import cosine
from agora.core.embeddings import Embedder, HashingEmbedder
from agora.core.models import User
from agora.modules.matching import deps, fingerprint, network, ranking, service
from agora.modules.matching import models as _models  # noqa: F401  (registers the matching tables)
from agora.modules.matching.evaluation.harness import use_embedder
from agora.modules.profile.service import _fields_text  # the exact profile text production embeds

from .profiles import Community

DISCOVER_LIMIT = 10  # the length of the list a member sees


@dataclass
class RaterLists:
    lists: dict[str, list[str]]  # arm -> person ids, best first
    ranker: str  # "network" or "classic" (no known author identity)
    pool: int  # people any arm could choose from


@contextlib.contextmanager
def default_switches() -> Iterator[None]:
    """Unset every matching switch for the duration, so "current" means the defaults and not this shell."""
    saved = {k: os.environ.pop(k) for k in list(os.environ) if k.startswith("AGORA_MATCHING_")}
    try:
        yield
    finally:
        os.environ.update(saved)


def colleagues_of(c: Community, rater_id: str) -> set[str]:
    """People already known from the record: either one is on the other's papers, or listed in `knows`."""
    me = c.people[rater_id]
    norm = fingerprint._key
    mine = {norm(k) for k in me.keys}
    my_coauthors = {norm(k) for w in me.works for k in w["coauthor_keys"]}
    out = set(me.knows)
    for other in c.people.values():
        theirs = {norm(k) for k in other.keys}
        if theirs & my_coauthors or mine & {norm(k) for w in other.works for k in w["coauthor_keys"]}:
            out.add(other.id)
    return out - {rater_id}


@contextlib.contextmanager
def _boundary(c: Community, connected: dict[str, set[str]], shown: set[str]) -> Iterator[None]:
    def profile(db: Any, uid: str) -> dict:
        return c.people[uid].profile()

    def text(db: Any, uid: str) -> str:
        return _fields_text(c.people[uid].profile())

    def visible(db: Any, uid: str, viewer: str | None) -> dict | None:
        return c.people[uid].profile() if uid in shown or uid == viewer else None

    fakes: dict[str, Any] = {
        "get_profile": profile, "matchable_profile": profile, "public_profile_text": text,
        "hidden_from_matching": lambda db, uid: False, "visible_profile": visible,
        "visible_profiles": lambda db, uids, viewer: {u: visible(db, u, viewer) or {} for u in uids},
        "overlap_profiles": lambda db, uids: {u: c.people[u].profile() for u in uids},
        "works_for": lambda db, uid: [dict(w) for w in c.people[uid].works],
        "private_works": lambda db, uid: [],
        "own_author_keys": lambda db, uid: set(c.people[uid].keys),
        "reachable_ids": lambda db, uids: set(uids),
        "blocked_ids": lambda db, uid: set(), "is_blocked": lambda db, a, b: False,
        "connected_or_pending": lambda db, uid: set(connected.get(uid, set())),
        "are_connected": lambda db, a, b: b in connected.get(a, set()),
        "has_pending": lambda db, a, b: False, "pending_with": lambda db, uid: set(),
        "is_minor": lambda db, uid: False, "minor_ids": lambda db, uids: set(),
        "teen_pair_allowed": lambda db, a, b: True,
    }
    saved = {name: getattr(deps, name) for name in fakes}
    for name, fn in fakes.items():
        setattr(deps, name, fn)
    try:
        yield
    finally:
        for name, fn in saved.items():
            setattr(deps, name, fn)


@contextlib.contextmanager
def _database(c: Community, embedder: Embedder) -> Iterator[Session]:
    """Everybody fingerprinted with `embedder`, in a database that is thrown away."""
    engine = core_db.make_engine("sqlite+pysqlite:///:memory:")
    core_db.Base.metadata.create_all(engine)
    db = Session(bind=engine, expire_on_commit=False)
    try:
        with use_embedder(embedder):
            for p in c.people.values():
                db.add(User(id=p.id, display_name=p.name, status="active", is_agent=False, adult_confirmed=True,
                            age_checked=True))
            db.flush()
            for pid in c.people:
                fingerprint.refresh(db, pid)
            yield db
    finally:
        db.rollback()
        db.close()
        engine.dispose()


def _configured_embedder() -> Embedder:
    s = get_settings()
    if not s.embedding_model:
        return HashingEmbedder(s.embedding_dim)
    from agora.core.embeddings_local import FastEmbedEmbedder

    return FastEmbedEmbedder(s.embedding_model, s.embedding_dim, cache_dir=s.embedding_cache_dir or None)


def build_lists(c: Community, per_arm: int, seed: int) -> dict[str, RaterLists]:
    raters = [p.id for p in c.raters]
    shown = {p.id for p in c.people.values() if p.may_be_shown}
    # Set aside before ranking, like existing connections: colleagues, and people who may not be shown to others.
    hidden = set(c.people) - shown
    connected = {r: (colleagues_of(c, r) | hidden) - {r} for r in raters}
    out: dict[str, RaterLists] = {}
    with default_switches(), _boundary(c, connected, shown):
        with _database(c, _configured_embedder()) as db:
            current: dict[str, list[str]] = {}
            rankers: dict[str, str] = {}
            for r in raters:
                cards = service.suggestions(db, r, limit=DISCOVER_LIMIT)
                current[r] = [x["user_id"] for x in cards
                              if x.get("shelf") != "known_colleague" and x["user_id"] in shown][:per_arm]
                me = fingerprint.get_fingerprint(db, r)
                known = bool(network.viewer_identity(db, r, None))
                rankers[r] = "network" if me is not None and network.enabled() and known else "classic"
        with _database(c, HashingEmbedder(get_settings().embedding_dim)) as db:
            prints = {pid: fingerprint.get_fingerprint(db, pid) for pid in c.people}
            for r in raters:
                me = prints[r]
                excluded = {r} | connected[r]
                pool = sorted(pid for pid in shown - excluded
                              if me is not None and prints[pid] is not None and ranking.pair_allowed(me, prints[pid]))
                sims = {pid: cosine(me.vector, prints[pid].vector) if me.vector and prints[pid].vector else 0.0
                        for pid in pool} if me is not None else {}
                words = sorted((pid for pid in pool if sims[pid] > 0.0), key=lambda u: (-sims[u], u))
                shared: dict[str, float] = {}
                if me is not None:
                    own = network.identity_keys(db, r, None)
                    shared, _, _ = network.network_candidates(db, me, excluded, own)
                coauthor = sorted((pid for pid in pool if shared.get(pid, 0.0) > 0.0), key=lambda u: (-shared[u], u))
                rng = random.Random(f"{seed}:random:{r}")
                fields = set(me.fields or []) if me is not None else set()
                same = [pid for pid in pool if fields & set(prints[pid].fields or [])]
                rest = [pid for pid in pool if pid not in set(same)]
                rng.shuffle(same)
                rng.shuffle(rest)
                out[r] = RaterLists(
                    lists={"current": current[r], "words": words[:per_arm], "coauthor": coauthor[:per_arm],
                           "random": (same + rest)[:per_arm]},
                    ranker=rankers[r], pool=len(pool))
    return out
