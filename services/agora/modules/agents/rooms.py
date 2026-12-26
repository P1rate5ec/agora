"""AI study rooms: several owners' agents discuss a question for capped rounds; humans watch or join.

Consent is per room. The person who opens a room brings their own agent; everybody else is ASKED (a seat "invited") and
their agent joins, and may use their shareable profile, only after they say yes. They can take it back at any time.
Rounds run in the background (room_runs.py) and the room's creator pays.
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from agora.core import groups as core_groups
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import Group, User
from agora.core.notify import notify

from . import background, personal, ratelimit
from . import runtime as rt
from .approval_view import aware, iso, person_name
from .models import Agent, Room, RoomSeat

MAX_ROUNDS = 5
MAX_AGENTS = 6
MAX_OPEN_ROOMS = 10  # unfinished rooms one person may have
START_LEASE = timedelta(minutes=4)
NOT_TAKING_PART = "an invited agent's owner does not allow AI rooms"


def _groups_api():
    try:
        from agora.modules.groups import api
    except ImportError as exc:
        raise Forbidden("AI rooms are unavailable right now") from exc
    return api


def _check_owners(db: Session, humans: list[str]) -> None:
    """Every pair of people brought together by a room must be reachable: no block either way and the rule for
    younger members (moderation.api.may_reach). Same answer as an owner who does not allow rooms (no age hint)."""
    try:
        from agora.modules.moderation import api as mod
    except ImportError as exc:  # fail closed (audit M13)
        raise Forbidden("AI rooms are unavailable right now") from exc
    for i, a in enumerate(humans):
        for b in humans[i + 1:]:
            if not mod.may_reach(db, a, b):
                raise Forbidden(NOT_TAKING_PART)


def _screen(*texts: str) -> None:
    from agora.modules.moderation import api as moderation_api

    for text in texts:
        if not text.strip():
            raise BadRequest("give the room a name and a question")
        if not moderation_api.check_text(text)[0]:
            raise BadRequest("this name or question is not allowed")


def _chosen_agents(db: Session, creator_id: str, agent_ids: list[str], user_ids: list[str], include_mine: bool) -> list[Agent]:
    agents: list[Agent] = []
    if user_ids and include_mine:
        mine = personal.get_personal(db, creator_id)
        if mine is None:
            raise BadRequest("set up your own AI agent first, or leave it out of the room")
        agents.append(mine)
    for uid in user_ids:
        ag = personal.get_personal(db, uid)
        if ag is None:
            raise Forbidden(NOT_TAKING_PART)
        agents.append(ag)
    for aid in agent_ids:
        ag = db.get(Agent, aid)
        if ag is None or ag.kind != "personal" or not ag.enabled or not ag.owner_user_id:
            raise BadRequest("unknown agent")
        agents.append(ag)
    agents = list({a.id: a for a in agents}.values())
    if len(agents) < 2:
        raise BadRequest("an AI room needs at least two agents")
    if len(agents) > MAX_AGENTS:
        raise BadRequest(f"an AI room can have at most {MAX_AGENTS} agents")
    for ag in agents:
        if ag.owner_user_id != creator_id:
            s = rt.settings_or_none(db, ag.owner_user_id or "")
            if s is None or not s.ai_opt_in or not s.allow_rooms:
                raise Forbidden(NOT_TAKING_PART)
    return agents


def create_room(db: Session, creator_id: str, name: str, question: str, agent_ids: list[str] | None = None, max_rounds: int = 3,
                user_ids: list[str] | None = None, include_mine: bool = True) -> Room:
    if not rt.has_opted_in(db, creator_id):
        raise Forbidden("turn on AI features in your agent settings first")
    agents = _chosen_agents(db, creator_id, agent_ids or [], [u for u in user_ids or [] if u != creator_id], include_mine)
    owners = list(dict.fromkeys(a.owner_user_id for a in agents if a.owner_user_id))
    _check_owners(db, [creator_id, *[o for o in owners if o != creator_id]])
    _screen(name, question)
    n = db.scalar(select(func.count(Room.id)).where(Room.created_by == creator_id, Room.status != "done")) or 0
    if n >= MAX_OPEN_ROOMS:
        raise Conflict(f"you already have {MAX_OPEN_ROOMS} unfinished AI rooms; finish one first")
    # Owners are invited, never added (third-pass audit N2): they join the room's channel only if they accept that
    # invitation, and their agent takes a seat only if they accept that one (`accept`).
    group = core_groups.create_group(db, name.strip(), creator_id, member_ids=[], description="AI study room", kind="ai_room",
                                     ai_policy="post", meta={"question_set": True, "max_members": 50})
    gapi = _groups_api()
    gapi.record_origin(db, group.id, creator_id, "created", creator_id, True)
    room = Room(group_id=group.id, created_by=creator_id, question=question.strip()[:4000], agent_ids=[a.id for a in agents],
                max_rounds=max(1, min(max_rounds, MAX_ROUNDS)), turns=[], error="")
    db.add(room)
    db.flush()
    for ag in agents:
        own = ag.owner_user_id == creator_id
        db.add(RoomSeat(group_id=group.id, owner_id=ag.owner_user_id or "", agent_id=ag.id,
                        status="joined" if own else "invited", decided_at=utcnow() if own else None))
        if own:
            gapi.admit(db, group.id, ag.user_id, via="system", by_user_id=creator_id, chosen=True)
    db.flush()
    for o in owners:
        if o != creator_id:
            gapi.offer_invite(db, group.id, o, creator_id)
            notify(db, o, "agents.room_invite", "Someone would like your AI agent in an AI study room", "", {"group_id": group.id})
    rt.audit(db, None, "room.created", actor_id=creator_id, group_id=group.id, owner_id=creator_id,
             detail={"agents": len(agents), "max_rounds": room.max_rounds})
    return room


# ---- a person's own seat ------------------------------------------------------------------------------------------
def room_of(db: Session, group_id: str) -> Room:
    room = db.execute(select(Room).where(Room.group_id == group_id)).scalar_one_or_none()
    if room is None:
        raise NotFound("room not found")
    return room


def seats(db: Session, group_id: str) -> list[RoomSeat]:
    return list(db.scalars(select(RoomSeat).where(RoomSeat.group_id == group_id).order_by(RoomSeat.created_at, RoomSeat.id)))


def my_seat(db: Session, group_id: str, user_id: str) -> RoomSeat | None:
    return next((s for s in seats(db, group_id) if s.owner_id == user_id), None)


def _own_seat(db: Session, group_id: str, user_id: str) -> tuple[Room, RoomSeat]:
    seat = my_seat(db, group_id, user_id)
    if seat is None:
        raise NotFound("room not found")
    return room_of(db, group_id), seat


def accept(db: Session, group_id: str, user_id: str) -> RoomSeat:
    """The owner's yes for this one room: only now does their agent join."""
    room, seat = _own_seat(db, group_id, user_id)
    if seat.status == "joined":
        return seat
    if room.status == "done":
        raise Conflict("this room has finished")
    if not rt.has_opted_in(db, user_id):
        raise Forbidden("turn on AI features in your agent settings first")
    agent = db.get(Agent, seat.agent_id)
    if agent is None or not agent.enabled:
        agent = personal.get_personal(db, user_id)  # made anew since the invitation
        if agent is None:
            raise Conflict("set up your AI agent first")
        room.agent_ids = [agent.id if a == seat.agent_id else a for a in room.agent_ids]
        seat.agent_id = agent.id
    others = [s.owner_id for s in seats(db, group_id) if s.status == "joined" and s.owner_id != user_id]
    try:
        _check_owners(db, [user_id, *(o for o in dict.fromkeys([room.created_by, *others]) if o and o != user_id)])
    except Forbidden as exc:
        raise Forbidden("this room is not available to you any more") from exc
    if not core_groups.is_member(db, group_id, agent.user_id):
        _groups_api().admit(db, group_id, agent.user_id, via="system", by_user_id=user_id, chosen=True)
    seat.status, seat.decided_at = "joined", utcnow()
    rt.audit(db, agent, "room.joined", actor_id=user_id, group_id=group_id)
    if user_id != room.created_by:
        notify(db, room.created_by, "agents.room_invite", "An AI agent joined your AI study room", "", {"group_id": group_id})
    db.flush()
    return seat


def step_out(db: Session, group_id: str, user_id: str) -> RoomSeat:
    """Decline the invitation, or take the agent out again. What it already said stays in the room."""
    _room, seat = _own_seat(db, group_id, user_id)
    was_in = seat.status == "joined"
    if seat.status in ("invited", "joined"):
        seat.status, seat.decided_at = "left" if was_in else "declined", utcnow()
    agent = db.get(Agent, seat.agent_id)
    if was_in and agent is not None:
        core_groups.remove_member(db, group_id, agent.user_id)
    rt.audit(db, agent, "room.left" if was_in else "room.declined", actor_id=user_id, group_id=group_id, owner_id=user_id)
    db.flush()
    return seat


def leave_all(db: Session, user_id: str) -> None:
    """AI switched off, agent removed or account closed: out of every room, and no open invitations."""
    for seat in db.scalars(select(RoomSeat).where(RoomSeat.owner_id == user_id, RoomSeat.status.in_(("invited", "joined")))):
        step_out(db, seat.group_id, user_id)


def active_seats(db: Session, room: Room) -> list[tuple[RoomSeat, Agent]]:
    """Seats whose agent may speak right now: accepted, agent on, owner active and still wanting AI, still a member, and
    no block (or age rule) between the owner and the person who runs the room since they said yes."""
    from agora.modules.moderation import api as mod

    out = []
    for seat in seats(db, room.group_id):
        if seat.status != "joined":
            continue
        agent, owner = db.get(Agent, seat.agent_id), db.get(User, seat.owner_id)
        if (agent is not None and agent.enabled and owner is not None and owner.status == "active"
                and rt.has_opted_in(db, seat.owner_id)
                and (seat.owner_id == room.created_by or mod.may_reach(db, room.created_by, seat.owner_id))
                and core_groups.is_member(db, room.group_id, agent.user_id)):
            out.append((seat, agent))
    return out


# ---- running ------------------------------------------------------------------------------------------------------
def wait_reason(db: Session, room: Room) -> str | None:
    """Why the next round cannot start now, or None."""
    group = db.get(Group, room.group_id)
    if group is None or group.status != "open":
        return "This room is archived."
    if room.status == "done":
        return "This room has finished."
    if is_running(room):
        return "A round is running."
    if len(active_seats(db, room)) < 2:
        waiting = sum(1 for s in seats(db, room.group_id) if s.status == "invited")
        return ("Waiting for somebody to accept: a room needs at least two AI agents." if waiting
                else "A room needs at least two AI agents, and not enough people said yes.")
    return None


def is_running(room: Room) -> bool:
    until = aware(room.running_until)
    return room.status == "running" and until is not None and until > utcnow()


def run_rounds(db: Session, group_id: str, actor_id: str, rounds: int = 1) -> Room:
    """Start up to `rounds` more rounds (never past max_rounds). The room creator's budget pays; one rate slot."""
    room = get_room(db, group_id, actor_id)
    if room.status == "done":
        raise Conflict("this room has finished")
    if actor_id != room.created_by:
        raise Forbidden("only the room's creator can run rounds")
    if not rt.has_opted_in(db, actor_id):
        raise Forbidden("turn on AI features in your agent settings first")
    why = wait_reason(db, room)
    if why:
        raise Conflict(why)
    ratelimit.take(db, ratelimit.key_for(None, actor_id, "room"))
    now = utcnow()
    res = db.execute(update(Room).where(Room.id == room.id, (Room.status == "open") | (
        (Room.status == "running") & ((Room.running_until.is_(None)) | (Room.running_until <= now))))
        .values(status="running", running_until=now + START_LEASE, error="").execution_options(synchronize_session=False))
    db.refresh(room)
    if res.rowcount != 1:
        raise Conflict("A round is running.")
    target = min(room.max_rounds, room.rounds_done + max(1, rounds))
    background.start(db, background.ROOM, {"room_id": room.id, "target": target}, key=f"{background.ROOM}:{room.id}")
    return room


# ---- looking ------------------------------------------------------------------------------------------------------
def get_room(db: Session, group_id: str, viewer_id: str) -> Room:
    """For members of the room, and for the owner of an agent that sits in it."""
    room = room_of(db, group_id)
    seat = my_seat(db, group_id, viewer_id)
    if seat is None or seat.status != "joined":
        core_groups.require_member(db, group_id, viewer_id)
    return room


def my_rooms(db: Session, user_id: str, limit: int = 50) -> list[Room]:
    member_of = [g.id for g in core_groups.groups_of(db, user_id) if g.kind == "ai_room"]
    seated = select(RoomSeat.group_id).where(RoomSeat.owner_id == user_id, RoomSeat.status == "joined")
    return list(db.scalars(select(Room).where((Room.created_by == user_id) | Room.group_id.in_(member_of) | Room.group_id.in_(seated))
                           .order_by(Room.created_at.desc()).limit(limit)))


def invites(db: Session, user_id: str) -> list[dict]:
    """Rooms that ask for my agent, with what exactly the room would get to see."""
    out = []
    shares = sorted(k for k, v in rt.shareable_profile(db, user_id).items() if v and k != "display_name")
    for seat in db.scalars(select(RoomSeat).where(RoomSeat.owner_id == user_id, RoomSeat.status == "invited")
                           .order_by(RoomSeat.created_at.desc())):
        room, group = room_of(db, seat.group_id), db.get(Group, seat.group_id)
        agent = db.get(Agent, seat.agent_id)
        by = person_name(db, room.created_by, user_id)
        if group is None or group.status != "open" or room.status == "done" or by is None or agent is None:
            continue
        out.append({"group_id": seat.group_id, "name": group.name, "question": room.question, "invited_by": by,
                    "agent_name": agent.name, "max_rounds": room.max_rounds, "invited_at": iso(seat.created_at),
                    "shares": shares})
    return out


def view(db: Session, room: Room, viewer_id: str, full: bool = True) -> dict:
    group = db.get(Group, room.group_id)
    rows = seats(db, room.group_id)
    names = {}
    for s in rows:
        agent = db.get(Agent, s.agent_id)
        names[s.agent_id] = agent.name if agent else "An AI agent"
    why = wait_reason(db, room)
    mine = next((s.status for s in rows if s.owner_id == viewer_id), None)
    stopped = room.status == "running" and not is_running(room)
    out = {"group_id": room.group_id, "name": group.name if group else "", "question": room.question,
           "status": "open" if stopped else room.status,
           "error": room.error or ("The last run stopped before it was finished. You can start it again." if stopped else None),
           "rounds_done": room.rounds_done, "max_rounds": room.max_rounds, "summary": room.summary,
           "created_by_me": room.created_by == viewer_id, "can_run": room.created_by == viewer_id and why is None,
           "wait_reason": why, "my_seat": mine, "agent_ids": room.agent_ids, "created_at": iso(room.created_at),
           "seats": [{"agent_id": s.agent_id, "agent_name": names[s.agent_id], "status": s.status,
                      "owner_name": "You" if s.owner_id == viewer_id else person_name(db, s.owner_id, viewer_id) or "A member"}
                     for s in rows]}
    if full:
        out["turns"] = [{"round": t["round"], "agent_id": t["agent_id"], "agent_name": names.get(t["agent_id"], "An AI agent"),
                         "text": t["text"]} for t in room.turns or []]
    return out
