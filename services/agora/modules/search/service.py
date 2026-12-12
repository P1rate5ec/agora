"""One search across people, groups, posts, papers and the viewer's own chats."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core.errors import NotFound
from agora.core.models import User

from . import content, limits, people
from .deps import log

TYPES = ("people", "groups", "posts", "questions", "papers", "messages")
# Pen test #3: three characters at least (two let a script walk every name pair "aa".."zz" in 676 calls).
MIN_QUERY, MAX_QUERY = 3, 200
PER_TYPE_IN_ALL = 5
RATE_LIMIT, RATE_WINDOW_S = 60, 60
RateLimited = limits.RateLimited


def allow(db: Session, user_id: str) -> bool:
    """Gentle per-member limit on every search (limits.py)."""
    return limits.allow(db, user_id, RATE_LIMIT, RATE_WINDOW_S)


def _run(db: Session, viewer: User, kind: str, q: str, limit: int) -> list[dict[str, Any]]:
    if kind == "people":
        return people.search_people(db, viewer.id, q, limit)
    if kind == "groups":
        return people.search_groups(db, viewer.id, q, limit)
    if kind == "posts":
        return content.search_posts(db, viewer, q, limit)
    if kind == "questions":
        from agora.modules.questions import api as questions  # core module: always present

        try:
            return questions.search_questions(db, viewer.id, q, limit)
        except Exception as exc:  # a safety lookup failed: fail closed, list the type as unavailable
            log.warning("search: question search failed (%s)", type(exc).__name__)
            raise content.Unavailable("Question search is not available right now.") from exc
    if kind == "papers":
        return content.search_papers(db, viewer.id, q, limit)
    return content.search_messages(db, viewer, q, limit)


def normalize_query(q: str | None) -> str:
    return " ".join((q or "").split())[:MAX_QUERY]


def search(db: Session, viewer_id: str, q: str | None, kind: str = "all", limit: int = 20,
           app_state: Any = None, rate_limited: bool = False) -> dict[str, Any]:
    """{query, type, results: [{type, id, title, snippet, url, score, ...}], counts: {type: n}, unavailable: {type: why}}.
    For type "all" each type contributes at most PER_TYPE_IN_ALL results, best first. `rate_limited` (the route)
    counts people searches against limits.take_people: over it, type people raises RateLimited and type all lists
    people as unavailable."""
    viewer = db.get(User, viewer_id)
    if viewer is None:
        raise NotFound("user not found")
    query = normalize_query(q)
    kinds = TYPES if kind == "all" else (kind,)
    out: dict[str, Any] = {"query": query, "type": kind, "results": [], "counts": {k: 0 for k in kinds}, "unavailable": {}}
    if len(query) < MIN_QUERY:
        return out
    per_type = min(limit, PER_TYPE_IN_ALL) if kind == "all" else limit
    results: list[dict[str, Any]] = []
    for k in kinds:
        try:
            if k == "people" and rate_limited:
                try:
                    limits.take_people(db, app_state, viewer_id)
                except RateLimited as exc:
                    if kind == "people":
                        raise
                    raise content.Unavailable(str(exc)) from exc
            found = _run(db, viewer, k, query, per_type)
        except content.Unavailable as exc:
            out["unavailable"][k] = str(exc)
            continue
        out["counts"][k] = len(found)
        results.extend(found)
    results.sort(key=lambda r: -r["score"])
    out["results"] = results if kind != "all" else results[: per_type * len(TYPES)]
    # Least data in logs: counts only, never the query or who searched.
    log.info("search type=%s results=%d", kind, len(out["results"]))
    return out
