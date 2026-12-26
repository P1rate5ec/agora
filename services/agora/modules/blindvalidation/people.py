"""Who may be the lab: arm's-length checks and the picker's search. Reasons never say that somebody blocked anybody."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, NotFound
from agora.core.models import GroupMember

from .models import BvStudy

UNAVAILABLE = "is not available for this study"
MAX_CANDIDATES = 12
SCAN = 40


def _groups(db: Session, user_id: str) -> set[str]:
    """Every group the member is or ever was in (past membership is a tie too)."""
    return set(db.execute(select(GroupMember.group_id).where(GroupMember.user_id == user_id)).scalars())


def lab_conflicts(db: Session, team_id: str, lab_id: str) -> list[str]:
    """Why `lab_id` is not independent of the team; empty when it is. Fails closed (errors propagate)."""
    if lab_id == team_id:
        return ["is the team"]
    from agora.modules.moderation import api as moderation
    from agora.modules.requests import api as requests_api

    if not moderation.may_reach(db, team_id, lab_id):  # blocked, banned, left, younger member: one neutral answer
        return [UNAVAILABLE]
    out: list[str] = []
    if requests_api.are_connected(db, team_id, lab_id):
        out.append("connected to the team")
    if _groups(db, team_id) & _groups(db, lab_id):
        out.append("shares a group with the team")
    # words the reason for members who opted out; fails closed
    from agora.modules.matching import api as matching

    tie = matching.coauthor_conflict(db, lab_id, [team_id], "the team")
    return [*out, tie] if tie else out


def require_independent(db: Session, team_id: str, lab_id: str) -> None:
    ties = lab_conflicts(db, team_id, lab_id)
    if ties:
        raise BadRequest("this lab is not at arm's length: " + "; ".join(ties))


def is_lab_person(db: Session, user_id: str) -> bool:
    from agora.core.models import User
    from agora.modules.account import api as account

    u = db.get(User, user_id)
    return u is not None and not u.is_agent and u.status == "active" and account.is_adult(db, user_id)


def candidates(db: Session, s: BvStudy, q: str) -> dict[str, Any]:
    """People the team can invite now: found by name or topic (or by the study's field), minus everyone with a tie,
    everyone already asked, and anyone the team may not see. `left_out` says only that some were left out."""
    from agora.modules.profile import api as profile

    q = " ".join(q.split())
    if q:
        from agora.modules.search import api as search

        found = [r["id"] for r in search.search(db, s.team_id, q, "people", 20)["results"]]
    else:
        from agora.modules.matching import api as matching

        text = f"{s.field} {s.title}".strip()
        found = [r["user_id"] for r in matching.search_people(db, text, exclude_user_ids=[s.team_id], limit=SCAN,
                                                              viewer_id=s.team_id, basis="public")]
    asked = set(s.past_lab_ids or [])
    ids = [i for i in dict.fromkeys(found) if i != s.team_id and i not in asked]
    cards = profile.visible_cards(db, ids, s.team_id, ("fields", "methods"))
    people: list[dict[str, Any]] = []
    left_out = False
    for uid in ids:
        card = cards.get(uid)
        if card is None or not is_lab_person(db, uid):
            continue
        if lab_conflicts(db, s.team_id, uid):
            left_out = True
            continue
        people.append({"user_id": uid, "display_name": card.get("display_name") or "Member",
                       "fields": list(card.get("fields") or [])[:4], "methods": list(card.get("methods") or [])[:4]})
        if len(people) >= MAX_CANDIDATES:
            break
    return {"people": people, "left_out": left_out}


def names(db: Session, s: BvStudy, viewer_id: str) -> dict[str, str]:
    return names_of(db, {i for i in (s.team_id, s.lab_id) if i}, viewer_id)


def names_of(db: Session, ids: set[str], viewer_id: str) -> dict[str, str]:
    """Names as the viewer may see them. `visible_names` leaves the viewer out, so their own is added here: a party
    must read its own name on its study and on the published record."""
    from agora.core.models import User
    from agora.modules.profile import api as profile

    ids = ids - {"deleted"}
    if not ids:
        return {}
    out = profile.visible_names(db, ids, viewer_id)
    me = db.get(User, viewer_id) if viewer_id in ids else None
    return {**out, viewer_id: me.display_name} if me is not None else out


def require_known_lab(db: Session, lab_id: str) -> None:
    if not is_lab_person(db, lab_id):
        raise NotFound("person not found")
