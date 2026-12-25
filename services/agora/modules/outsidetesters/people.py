"""Independence and credentials: who may test, who may arbitrate, and the arbiter picker."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, NotFound
from agora.core.models import GroupMember, User

from .common import admin_ids, is_gone, log
from .models import Programme

MAX_CANDIDATES = 12


def tester_evidence(db: Session, user_id: str, field: str) -> list[str]:
    """Verified credentials only: papers in the field from a verified source, or profile badges Agora gave out.
    A paper a member merely claimed (`unverified`) is not a credential."""
    ev: list[str] = []
    f = " ".join(field.lower().split())
    try:
        from agora.modules.integrations import api as integ

        for w in integ.works_for(db, user_id):
            if w.get("unverified"):
                continue
            named = {" ".join(str(t.get(k) or "").lower().split()) for t in w.get("topics") or [] for k in ("field", "name")}
            if f in named:
                ev.append(f"paper:{w.get('doi') or w.get('title', '')[:80]}")
    except Exception as exc:  # noqa: BLE001 - a source that cannot be read means less evidence, never more
        log.warning("tester evidence: works unavailable (%s)", type(exc).__name__)
    try:
        from agora.modules.profile import api as profile_api

        for b in (profile_api.persona_for(db, user_id) or {}).get("badges") or []:
            if isinstance(b, str) and b.lower() in (f"field:{f}", "security:verified"):
                ev.append(f"badge:{b}")
    except Exception as exc:  # noqa: BLE001
        log.warning("tester evidence: badges unavailable (%s)", type(exc).__name__)
    return ev[:50]


def ever_member(db: Session, group_id: str, user_id: str) -> bool:
    return db.execute(select(GroupMember.id).where(GroupMember.group_id == group_id, GroupMember.user_id == user_id)
                      .limit(1)).first() is not None


def _groups(db: Session, user_ids: list[str]) -> set[str]:
    return set(db.execute(select(GroupMember.group_id).where(GroupMember.user_id.in_(user_ids))).scalars())


def ties(db: Session, user_id: str, others: list[str], label: str) -> list[str]:
    """Why `user_id` is not at arm's length from `others` (people named `label` in the text). Fails closed."""
    others = [o for o in others if not is_gone(o)]
    if user_id in others:
        return [f"is {label}"]
    if not others:
        return []
    from agora.modules.matching import api as matching
    from agora.modules.requests import api as requests_api

    out: list[str] = []
    if any(requests_api.are_connected(db, user_id, o) for o in others):
        out.append(f"connected to {label}")
    if _groups(db, [user_id]) & _groups(db, others):
        out.append(f"shares a group with {label}")
    tie = matching.coauthor_conflict(db, user_id, others, label)
    return [*out, tie] if tie else out


def owner_ties(db: Session, group_id: str, created_by: str, user_id: str) -> list[str]:
    if ever_member(db, group_id, user_id):
        return ["is or was a member of the owner's group"]
    return ties(db, user_id, list(dict.fromkeys([created_by, *admin_ids(db, group_id)])), "the owner's side")


def is_arbiter_person(db: Session, user_id: str) -> bool:
    from agora.modules.account import api as account

    u = db.get(User, user_id)
    return u is not None and not u.is_agent and u.status == "active" and account.is_adult(db, user_id)


def require_neutral_arbiter(db: Session, group_id: str, created_by: str, arbiter_id: str, testers: list[str]) -> None:
    """The arbiter must be a reachable adult with no tie to the owner's side, nor to a tester whose dispute waits."""
    from agora.modules.moderation import api as moderation

    if arbiter_id != created_by and not is_arbiter_person(db, arbiter_id):
        raise NotFound("person not found")
    why = owner_ties(db, group_id, created_by, arbiter_id) or ties(db, arbiter_id, testers, "a tester with an open dispute")
    if why:
        raise BadRequest("the arbiter must be independent: this person " + "; ".join(why))
    if not moderation.may_reach(db, created_by, arbiter_id):
        raise BadRequest("this person is not available as an arbiter")


def arbiter_candidates(db: Session, group_id: str, user_id: str, q: str) -> dict[str, Any]:
    from agora.modules.profile import api as profile

    q = " ".join(q.split())
    if q:
        from agora.modules.search import api as search

        found = [r["id"] for r in search.search(db, user_id, q, "people", 20)["results"]]
    else:
        from agora.modules.matching import api as matching

        found = [r["user_id"] for r in matching.search_people(db, "peer review research methods evaluation",
                                                              exclude_user_ids=[user_id], limit=20, viewer_id=user_id,
                                                              basis="public")]
    cards = profile.visible_cards(db, found, user_id, ("fields",))
    people, left_out = [], False
    for uid in dict.fromkeys(found):
        card = cards.get(uid)
        if card is None or uid == user_id or not is_arbiter_person(db, uid):
            continue
        if owner_ties(db, group_id, user_id, uid):
            left_out = True
            continue
        people.append({"user_id": uid, "display_name": card.get("display_name") or "Member",
                       "fields": list(card.get("fields") or [])[:4]})
        if len(people) >= MAX_CANDIDATES:
            break
    return {"people": people, "left_out": left_out}


def independent_of_tester(db: Session, p: Programme, tester_id: str) -> bool:
    return not ties(db, p.arbiter_id, [tester_id], "the tester")
