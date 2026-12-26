"""Who is an insider of a scope (verified evidence only), who is tied to whom, and who gets asked."""
from __future__ import annotations

import logging
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.models import GroupMember, User
from agora.core.notify import notify

from .checks import clean
from .models import Review, Statement

log = logging.getLogger("agora.folklore")

MAX_REVIEWERS = 40
SCAN_LIMIT = 2000
_STOP = {"the", "of", "and", "in", "on", "for", "to", "an", "at", "by", "with", "or"}


def _tokens(s: str) -> set[str]:
    return {t for t in re.findall(r"[^\W_]+", clean(s).casefold()) if len(t) > 1}


def evidence(db: Session, user_id: str) -> list[str]:
    """Verified evidence only, one string per thing: titles, topic names and fields of works matched to the member's
    signed-in ORCID iD, and shown persona badges. Never the self-declared profile or claimed, unverified works."""
    parts: list[str] = []
    try:
        from agora.modules.integrations import api as integ

        for w in integ.works_for(db, user_id):
            if w.get("unverified") is not False:
                continue
            parts.append(w.get("title") or "")
            for t in w.get("topics") or []:
                parts += [t.get("name") or "", t.get("field") or ""]
    except Exception:  # noqa: BLE001
        log.debug("folklore: works unavailable")
    try:
        from agora.modules.profile import api as profile_api

        parts.extend((profile_api.persona_for(db, user_id) or {}).get("badges") or [])
    except Exception:  # noqa: BLE001
        log.debug("folklore: persona unavailable")
    return [p for p in parts if p]


def is_insider(db: Session, user_id: str, scope_name: str) -> bool:
    """The whole scope name must appear inside one piece of evidence (words scattered over papers do not count)."""
    need = _tokens(scope_name)
    return bool(need - _STOP) and any(need <= _tokens(p) for p in evidence(db, user_id))


def suggested_scopes(db: Session, user_id: str) -> list[str]:
    """Names the member can certainly write about: their verified topics, fields and badges."""
    out: dict[str, str] = {}
    try:
        from agora.modules.integrations import api as integ

        for w in integ.works_for(db, user_id):
            if w.get("unverified") is False:
                for t in w.get("topics") or []:
                    for v in (t.get("name"), t.get("field")):
                        if v:
                            out.setdefault(v.casefold(), v)
    except Exception:  # noqa: BLE001
        log.debug("folklore: works unavailable")
    try:
        from agora.modules.profile import api as profile_api

        for b in (profile_api.persona_for(db, user_id) or {}).get("badges") or []:
            out.setdefault(b.casefold(), b)
    except Exception:  # noqa: BLE001
        log.debug("folklore: persona unavailable")
    return sorted(out.values(), key=str.casefold)[:50]


def _groups(db: Session, user_id: str) -> set[str]:
    rows = db.execute(select(GroupMember.group_id).where(GroupMember.user_id == user_id, GroupMember.left_at.is_(None)))
    return set(rows.scalars())


def _keys_and_dois(db: Session, user_id: str) -> tuple[set[str], set[str]]:
    try:
        from agora.modules.integrations import api as integ

        works = integ.works_for(db, user_id)
    except Exception:  # noqa: BLE001
        return set(), set()
    keys = {k.lower().replace("https://orcid.org/", "") for w in works for k in (w.get("coauthor_keys") or [])}
    return keys, {w["doi"] for w in works if w.get("doi")}


def tied(db: Session, a: str, b: str, cache: dict | None = None) -> bool:
    """Same group (current) or co-authors (shared DOI, or one's ORCID in the other's co-author keys)."""
    cache = cache if cache is not None else {}

    def info(uid: str) -> tuple[Any, ...]:
        if uid not in cache:
            u = db.get(User, uid)
            keys, dois = _keys_and_dois(db, uid)
            cache[uid] = (_groups(db, uid), keys, dois, (u.orcid or "").lower() if u else "")
        return cache[uid]

    ga, ka, da, oa = info(a)
    gb, kb, db_, ob = info(b)
    return bool(ga & gb) or bool(da & db_) or (bool(oa) and oa in kb) or (bool(ob) and ob in ka)


def independent_count(db: Session, user_ids: list[str], cache: dict | None = None) -> int:
    """Number of clusters of mutually tied confirmers (a tied cluster counts once)."""
    parent = {u: u for u in user_ids}
    cache = cache if cache is not None else {}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, a in enumerate(user_ids):
        for b in user_ids[i + 1:]:
            if tied(db, a, b, cache):
                parent[find(a)] = find(b)
    return len({find(u) for u in user_ids})


def reachable(db: Session, user_ids: list[str]) -> set[str]:
    """Accounts that may still take part (not banned, deactivated, deleted or age held)."""
    from agora.modules.moderation import api as mod_api

    return mod_api.reachable_ids(db, user_ids)


def invite(db: Session, st: Statement) -> int:
    """Ask up to MAX_REVIEWERS independent insiders who have not been asked yet. Returns how many are asked now."""
    asked = set(db.scalars(select(Review.reviewer_id).where(Review.statement_id == st.id)))
    if len(asked) >= MAX_REVIEWERS:
        return len(asked)
    ids: list[str] = []
    try:
        from agora.modules.matching import api as matching_api

        ids = [r["user_id"] for r in matching_api.search_people(db, st.scope_name,
                                                                exclude_user_ids=[st.submitter_id], limit=100)]
    except Exception:  # noqa: BLE001
        ids = []
    scan = db.scalars(select(User.id).where(User.status == "active", User.is_agent.is_(False))
                      .order_by(User.created_at.desc()).limit(SCAN_LIMIT))
    ids = [u for u in dict.fromkeys([*ids, *scan]) if u != st.submitter_id and u not in asked]
    ok = reachable(db, ids)
    cache: dict = {}
    total = len(asked)
    for uid in ids:
        if total >= MAX_REVIEWERS:
            break
        if uid not in ok or not is_insider(db, uid, st.scope_name) or tied(db, st.submitter_id, uid, cache):
            continue
        rv = Review(statement_id=st.id, reviewer_id=uid)
        db.add(rv)
        db.flush()
        total += 1
        notify(db, uid, "folklore.review", "Insiders of your field asked: is this true?", "", {"review_id": rv.id})
    return total
