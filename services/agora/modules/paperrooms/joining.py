"""Who may see and enter a paper room. Nobody is ever put into a room: people walk in themselves (`join_room`), or
accept an invitation of its group (groups module).

- `mine` rooms: by invitation only. Everyone else gets the same 404 as for a room that does not exist.
- `network` rooms: the host's connections may look at the title and walk in, as long as the host is still there and
  the newcomer may reach every person inside (blocks both ways, the rule for younger members). Checked again at the
  moment of joining, under the group lock (groups.api.admit)."""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.errors import NotFound
from agora.core.models import Group

from .models import PaperRoom

MISSING = "paper room not found"
OPEN_LIMIT = 30


def _connections(db: Session, user_id: str) -> list[str]:
    from agora.modules.requests.api import connections_of

    return list(connections_of(db, user_id))


def _may_join(db: Session, group_id: str, user_id: str) -> bool:
    """Joining a room shares a channel with everyone in it, so the joiner must be able to reach each human member
    (no block either way, the rule for younger members; moderation.api.may_reach), and an admin's removal stands
    (third-pass audit N2, N14). A member whose account is closed or paused is not there to be reached: only a block
    with them still counts. Fails closed when either module is missing."""
    from agora.modules.groups import api as gapi
    from agora.modules.moderation import api as mod

    if gapi.is_removed(db, group_id, user_id):
        return False
    humans = [m for m in groups.member_ids(db, group_id, humans_only=True) if m != user_id]
    if mod.blocked_ids(db, user_id) & set(humans) or mod.blocked_by(db, user_id) & set(humans):
        return False
    here = mod.reachable_ids(db, humans)
    return mod.is_reachable(db, user_id) and all(mod.may_reach(db, user_id, m) for m in humans if m in here)


def can_join(db: Session, room: PaperRoom, user_id: str, connections: set[str] | None = None) -> bool:
    from agora.modules.moderation import api as mod

    if room.audience != "network":
        return False
    conns = connections if connections is not None else set(_connections(db, user_id))
    group = db.get(Group, room.group_id)
    return (room.created_by in conns and group is not None and group.status != "archived"
            and groups.is_member(db, room.group_id, room.created_by) and mod.is_reachable(db, room.created_by)
            and _may_join(db, room.group_id, user_id))


def _admit(db: Session, room: PaperRoom, user_id: str) -> None:
    """The person walks in on their own: the groups module checks everything (archived, ban, blocks, a free seat).
    Not counted as `chosen` for the rule for younger members, as before."""
    from agora.modules.groups import api as gapi

    gapi.admit(db, room.group_id, user_id, via="system", by_user_id=room.created_by, chosen=False, self_join=True)


def join_room(db: Session, room_id: str, user_id: str) -> PaperRoom:
    room = db.get(PaperRoom, room_id)
    if room is None:
        raise NotFound(MISSING)
    if groups.is_member(db, room.group_id, user_id):
        return room
    if not can_join(db, room, user_id):
        raise NotFound(MISSING)
    _admit(db, room, user_id)
    return room


def _same_paper(db: Session, ids: list[tuple[str, str]]) -> list[PaperRoom]:
    conds = [getattr(PaperRoom, col) == val for col, val in ids if val]
    if not conds:
        return []
    return list(db.execute(select(PaperRoom).where(or_(*conds)).order_by(PaperRoom.created_at).limit(200)).scalars())


def my_room_for(db: Session, ids: list[tuple[str, str]], user_id: str) -> PaperRoom | None:
    return next((r for r in _same_paper(db, ids) if groups.is_member(db, r.group_id, user_id)), None)


def _find_existing(db: Session, ids: list[tuple[str, str]], user_id: str, audience: str) -> PaperRoom | None:
    """The room for this paper the person is already in; with `network` (they asked to join an existing room, see
    `join_existing`) also a connection's open room, which they then enter."""
    mine = my_room_for(db, ids, user_id)
    if mine is not None or audience != "network":
        return mine
    conns = set(_connections(db, user_id))
    for r in _same_paper(db, ids):
        if r.created_by in conns and can_join(db, r, user_id, conns):
            try:
                _admit(db, r, user_id)
            except HTTPException:  # archived or full: this person gets a room of their own instead
                continue
            return r
    return None


def door_view(db: Session, room: PaperRoom, viewer_id: str) -> dict[str, Any]:
    """What someone who may walk in sees before they do: the paper, the host and how many people are inside."""
    from agora.modules.profile import api as profile

    names = profile.visible_names(db, [room.created_by], viewer_id)
    return {"id": room.id, "title": room.title, "year": room.year, "authors": (room.authors or [])[:3],
            "host": {"user_id": room.created_by, "display_name": names.get(room.created_by, "A connection")},
            "people": len(groups.member_ids(db, room.group_id, humans_only=True))}


def open_rooms(db: Session, user_id: str, ids: list[tuple[str, str]] | None = None) -> list[dict[str, Any]]:
    """Open rooms of my connections that I could walk into now (all, or for one paper)."""
    conns = set(_connections(db, user_id))
    if not conns:
        return []
    if ids is not None:
        rooms = [r for r in _same_paper(db, ids) if r.created_by in conns]
    else:
        rooms = list(db.execute(select(PaperRoom).where(
            PaperRoom.created_by.in_(sorted(conns)), PaperRoom.audience == "network")
            .order_by(PaperRoom.created_at.desc()).limit(OPEN_LIMIT * 3)).scalars())
    out = []
    for r in rooms:
        if len(out) >= OPEN_LIMIT:
            break
        if not groups.is_member(db, r.group_id, user_id) and can_join(db, r, user_id, conns):
            out.append(door_view(db, r, user_id))
    return out


def door(db: Session, room_id: str, user_id: str) -> dict[str, Any]:
    room = db.get(PaperRoom, room_id)
    if room is None or groups.is_member(db, room.group_id, user_id) or not can_join(db, room, user_id):
        raise NotFound(MISSING)
    return door_view(db, room, user_id)
