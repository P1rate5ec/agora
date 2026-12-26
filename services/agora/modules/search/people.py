"""People and groups search. Only what the viewer may already see can produce a hit."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from agora.core.models import Group, GroupMember, User

from .deps import (
    Unavailable,
    blocked,
    discoverable_by_email,
    hidden_from_search,
    lazy,
    log,
    may_find,
    may_find_many,
    safety,
)
from .keyword import Query, as_text, joined
from .text import (
    contains,
    doc_score,
    fold,
    like_pattern,
    plain,
    query_words,
    result,
    snippet,
    title_score,
    word_in,
    word_list,
)

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CANDIDATES = 200
MAX_PEOPLE = 20  # pen test #3: at most this many people per query, whatever `limit` asks (no paging past it)
# A profile is "discoverable" by the viewer when they may see at least one of these research fields. For anyone
# else a name produces a hit only on whole words (no prefix walk: "lov", "love", ... never reveal "Lovelace").
DISCOVERABLE_FIELDS = ("bio", "fields", "methods", "topics", "open_questions", "goals")
SNIPPET_FIELDS = ("bio", "topics", "fields", "methods", "open_questions", "goals", "career_stage")


def _visible(db: Session, user: User, viewer_id: str) -> dict[str, Any] | None:
    prof = safety("profile.api")
    if prof is None:
        return {"user_id": user.id, "display_name": user.display_name}
    return prof.visible_profile(db, user.id, viewer_id)


def _visible_many(db: Session, users: dict[str, User], viewer_id: str) -> dict[str, dict[str, Any]]:
    """`_visible` for many members: profile.api.visible_cards (one batch) when offered, else one by one."""
    prof = safety("profile.api")
    fn = getattr(prof, "visible_cards", None) if prof is not None else None
    if fn is not None:
        fields = tuple(dict.fromkeys((*DISCOVERABLE_FIELDS, *SNIPPET_FIELDS)))
        return dict(fn(db, set(users), viewer_id, fields))
    return {uid: v for uid, u in users.items() if (v := _visible(db, u, viewer_id))}


def _active_humans(db: Session, ids: set[str]) -> dict[str, User]:
    if not ids:
        return {}
    rows = db.execute(select(User).where(User.id.in_(ids), User.status == "active", User.is_agent.is_(False))).scalars()
    users = {u.id: u for u in rows}
    hidden = hidden_from_search(db, set(users))  # the member's own "appear in search" setting (pen test #3)
    users = {k: u for k, u in users.items() if k not in hidden}
    mod = safety("moderation.api")
    if mod is None or not hasattr(mod, "reachable_ids"):
        return users
    try:
        live = set(mod.reachable_ids(db, set(users)))  # the one rule: age-held and never-checked accounts are not shown
    except Exception as exc:
        log.warning("safety_check_failed check=search_reachable_ids")
        raise Unavailable("Search is not available right now. Try again later.") from exc
    return {k: u for k, u in users.items() if k in live}


def _profile_candidates(db: Session, query: Query) -> set[str]:
    """Ids whose profile mentions the query's words in any field (read-only prefilter; visibility is checked
    afterwards)."""
    models = lazy("profile.models")
    profile = getattr(models, "Profile", None) if models else None
    if profile is None:
        return set()
    doc = joined(profile.display_name, profile.bio, as_text(profile.topics), as_text(profile.fields),
                 as_text(profile.methods), as_text(profile.open_questions), as_text(profile.goals))
    stmt = (select(profile.user_id).where(query.matches(doc))
            .order_by(query.rank(profile.display_name, doc).desc(), profile.user_id).limit(CANDIDATES))
    return set(db.execute(stmt).scalars().all())


def _semantic(db: Session, viewer_id: str, q: str, exclude: set[str], limit: int) -> dict[str, float]:
    """Meaning-based candidates from PUBLIC fields only (viewer_id given -> matching's public vector, audit N4)."""
    mod = lazy("matching.api")
    if mod is None:
        return {}
    try:
        hits = mod.search_people(db, q, exclude_user_ids=exclude, limit=limit, viewer_id=viewer_id, basis="public")
        return {h["user_id"]: float(h.get("score", 0)) for h in hits}
    except Exception:  # noqa: BLE001
        log.warning("search: meaning-based people search failed")
        return {}


def _person(vis: dict[str, Any], q: str, score: float) -> dict[str, Any]:
    name = vis.get("display_name") or "Member"
    field = next((f for f in SNIPPET_FIELDS if contains(vis.get(f), q)), None)
    field = field or next((f for f in SNIPPET_FIELDS if any(contains(vis.get(f), w) for w in query_words(q))), None)
    field = field or next((f for f in SNIPPET_FIELDS if vis.get(f)), None)
    snip = snippet(vis.get(field), q) if field else ""
    return result("people", vis["user_id"], name, snip, f"/profile/{vis['user_id']}", score)


def discoverable(vis: dict[str, Any]) -> bool:
    return any(vis.get(f) for f in DISCOVERABLE_FIELDS)


def whole_word_name(name: str, q: str) -> bool:
    """Every word of the query is a whole word of the name (ignoring case and accents)."""
    words = set(word_list(fold(name)))
    qwords = word_list(fold(q))
    return bool(qwords) and all(w in words for w in qwords)


def name_score(vis: dict[str, Any], q: str) -> float:
    """title_score on the name, limited to whole-word hits for a profile the viewer may not discover (pen test #3)."""
    name = vis.get("display_name") or ""
    score = title_score(name, q)
    if score and not discoverable(vis) and not whole_word_name(name, q):
        return 0.0
    return score


def words_score(vis: dict[str, Any], q: str) -> float:
    """Every word of the query is in what the viewer may see: 0.5, or 0.4 when a typo had to be forgiven, else 0.
    For a profile the viewer may not discover, a name counts by whole words only and nothing is forgiven, so neither
    prefixes nor near spellings can be used to walk names."""
    name = fold(vis.get("display_name") or "")
    fields = fold(" ".join(plain(vis.get(f)) for f in SNIPPET_FIELDS))
    open_profile = discoverable(vis)
    name_words = set(word_list(name))
    words = [fold(w) for w in query_words(q)]
    exact = [w in fields or (w in name if open_profile else w in name_words) for w in words]
    if all(exact):
        return 0.5
    if not open_profile:
        return 0.0
    near = f"{name} {fields}"
    return 0.4 if all(ok or word_in(w, near, typos=True) for ok, w in zip(exact, words, strict=True)) else 0.0


def _by_email(db: Session, viewer_id: str, q: str, hidden: set[str]) -> list[dict[str, Any]]:
    user = db.execute(select(User).where(func.lower(User.email) == q.lower(), User.status == "active",
                                         User.is_agent.is_(False))).scalars().first()
    if user is None or user.id == viewer_id or user.id in hidden or not discoverable_by_email(db, user.id):
        return []
    if user.id not in _active_humans(db, {user.id}) or not may_find(db, viewer_id, user.id):
        return []
    vis = _visible(db, user, viewer_id)
    return [_person(vis, q, 1.0)] if vis else []


def search_people(db: Session, viewer_id: str, q: str, limit: int, whole_word_only: bool = False) -> list[dict[str, Any]]:
    """`whole_word_only` (two-letter queries, review L2): a hit only when the query is a whole word of the shown name;
    no profile text, no meaning-based candidates."""
    limit = min(limit, MAX_PEOPLE)
    hidden = blocked(db, viewer_id)
    if EMAIL.match(q):  # an address is looked up exactly, and only for members who opted in
        return _by_email(db, viewer_id, q, hidden)
    query = Query(db, q)
    if whole_word_only:  # the word itself, at the start, the end or between spaces (no substring walk)
        name = query.folded(User.display_name)
        w = like_pattern(query.phrase)[1:-1]
        stmt = select(User.id).where(or_(name == query.phrase, name.like(f"{w} %", escape="\\"),
                                         name.like(f"% {w}", escape="\\"), name.like(f"% {w} %", escape="\\")))
    else:
        stmt = select(User.id).where(query.matches(User.display_name)).order_by(
            query.rank(User.display_name, User.display_name).desc(), User.id)
    by_name = set(db.execute(stmt.limit(CANDIDATES)).scalars().all())
    sem = {} if whole_word_only else _semantic(db, viewer_id, q, hidden | {viewer_id}, limit)
    ids = (by_name | (set() if whole_word_only else _profile_candidates(db, query)) | set(sem)) - hidden - {viewer_id}
    # One batch for every candidate (no query per person): who may be shown, what of them, who may be found.
    users = _active_humans(db, ids)
    cards = _visible_many(db, users, viewer_id)
    findable = may_find_many(db, viewer_id, set(cards))
    out = []
    for uid in users:
        vis = cards.get(uid)
        if not vis or uid not in findable:
            continue
        if whole_word_only:
            if whole_word_name(vis.get("display_name") or "", q):
                out.append(_person(vis, q, title_score(vis.get("display_name") or "", q) or 0.5))
            continue
        text = name_score(vis, q) or words_score(vis, q)
        score = max(text, 0.6 * sem.get(uid, 0.0))
        if score <= 0:  # a hidden field alone never makes a hit
            continue
        out.append(_person(vis, q, score))
    out.sort(key=lambda r: (-r["score"], fold(r["title"]), r["id"]))
    return out[:limit]


def search_groups(db: Session, viewer_id: str, q: str, limit: int) -> list[dict[str, Any]]:
    """Groups the viewer is in, plus groups listed publicly (groups.api.is_listed: public, open, not an interview or post
    discussion, creator not in a block with the viewer). Private groups never show to non-members, whatever the query.
    `state` is the viewer's own membership state; non-members get the join page (preview + ask to join) as `url`."""
    gapi = lazy("groups.api")
    if gapi is None or not hasattr(gapi, "is_listed"):
        raise Unavailable("Group search is not available right now.")
    query = Query(db, q)
    doc = joined(Group.name, Group.description)
    rows = db.execute(select(Group).where(Group.status != "archived", query.matches(doc))
                      .order_by(query.rank(Group.name, doc).desc(), Group.id).limit(CANDIDATES)).scalars().all()
    hidden = blocked(db, viewer_id, strict=True)
    off = gapi.off_kinds() if hasattr(gapi, "off_kinds") else set()  # groups of a switched-off feature
    rows = [g for g in rows if g.kind not in off]
    mine = set(db.scalars(select(GroupMember.group_id).where(
        GroupMember.group_id.in_([g.id for g in rows]), GroupMember.user_id == viewer_id,
        GroupMember.left_at.is_(None)))) if rows else set()
    listed = [g for g in rows if g.id in mine or gapi.is_listed(g, hidden)]
    states = gapi.membership_states(db, [g.id for g in listed if g.id not in mine], viewer_id)
    out = []
    for g in listed:
        member = g.id in mine
        state = "member" if member else states[g.id]
        if state == "banned":
            continue
        score = doc_score(g.name, g.description, q)
        url = f"/chats/{g.id}" if member else f"/join/{g.id}"
        out.append(result("groups", g.id, g.name, snippet(g.description, q), url,
                          min(1.0, score + (0.05 if member else 0)), member=member, state=state))
    out.sort(key=lambda r: -r["score"])
    return out[:limit]
