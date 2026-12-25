"""One search across people, groups, posts, papers and the viewer's own chats."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from agora.core.errors import NotFound
from agora.core.models import User

from . import content, limits, people
from .deps import log
from .text import cjk_word

TYPES = ("people", "groups", "posts", "questions", "papers", "messages")
# Pen test #3: three characters at least (two let a script walk every name pair "aa".."zz" in 676 calls).
MIN_QUERY, MAX_QUERY = 3, 200
# Review L2: a two-letter surname ("Li", "Wu", "Ng") is searchable, but only as an exact whole word of a member's name
# (people only; no prefix, profile-text or meaning-based matching), so it can't be used to walk names. Two Chinese,
# Japanese or Korean characters are a whole word, not a fragment: they search everything (text.cjk_word).
_SHORT_NAME = re.compile(r"\w{2}", re.UNICODE)
PER_TYPE_IN_ALL = 5
RATE_LIMIT, RATE_WINDOW_S = 60, 60
# Totals per type (`totals`): exact up to the cap, then "more". People stay bucketed at 20 so a count can never be
# used to enumerate members (how many match "a b c" beyond what a result page already shows); other types are counted
# up to 100 (each source also reads a bounded number of candidates, so "more" means "at least this many").
PEOPLE_COUNT_CAP, COUNT_CAP = 20, 100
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
    """{query, type, results: [{type, id, title, snippet, url, score, ...}], counts: {type: n returned},
    totals: {type: {count, more}}, unavailable: {type: why}}.
    For type "all" each type contributes at most PER_TYPE_IN_ALL results, best first. `rate_limited` (the route)
    counts people searches against limits.take_people: over it, type people raises RateLimited and type all lists
    people as unavailable."""
    viewer = db.get(User, viewer_id)
    if viewer is None:
        raise NotFound("user not found")
    query = normalize_query(q)
    kinds = TYPES if kind == "all" else (kind,)
    out: dict[str, Any] = {"query": query, "type": kind, "results": [], "counts": {k: 0 for k in kinds},
                           "totals": {k: {"count": 0, "more": False} for k in kinds}, "unavailable": {}}
    too_short = len(query) < MIN_QUERY and not cjk_word(query)
    short = too_short and bool(_SHORT_NAME.fullmatch(query))
    if too_short and not (short and "people" in kinds):
        return out
    per_type = min(limit, PER_TYPE_IN_ALL) if kind == "all" else limit
    results: list[dict[str, Any]] = []
    for k in kinds:
        if short and k != "people":
            continue
        try:
            if k == "people" and rate_limited:
                try:
                    limits.take_people(db, app_state, viewer_id)
                except RateLimited as exc:
                    if kind == "people":
                        raise
                    raise content.Unavailable(str(exc)) from exc
            # People search itself stops at people.MAX_PEOPLE (20): reaching it reads as "20+", never more exact.
            cap = PEOPLE_COUNT_CAP if k == "people" else COUNT_CAP
            found = (people.search_people(db, viewer.id, query, cap, whole_word_only=True) if short
                     else _run(db, viewer, k, query, max(per_type, cap if k == "people" else cap + 1)))
        except content.Unavailable as exc:
            out["unavailable"][k] = str(exc)
            out["totals"].pop(k, None)
            continue
        more = len(found) >= cap if k == "people" else len(found) > cap
        out["totals"][k] = {"count": min(len(found), cap), "more": more}
        found = found[:per_type]
        out["counts"][k] = len(found)
        results.extend(found)
    results.sort(key=lambda r: -r["score"])
    out["results"] = results if kind != "all" else results[: per_type * len(TYPES)]
    # Least data in logs: counts only, never the query or who searched.
    log.info("search type=%s results=%d", kind, len(out["results"]))
    return out
