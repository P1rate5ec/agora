"""Running an AI room's rounds in the background, one saved turn at a time.

After every turn the turn is stored on the room and committed (background.begin), so a crash loses at most one turn and
a rerun goes on where it stopped instead of repeating what was already posted. `running_until` is the heartbeat: a
second worker that picks the same job up while the first is alive steps back.
"""
from __future__ import annotations

import json
import logging
from datetime import timedelta

from sqlalchemy.orm import Session

from agora.core import sideeffects
from agora.core.ids import utcnow
from agora.core.models import Group
from agora.core.notify import notify

from . import background, failures, rooms
from . import runtime as rt
from .approval_view import aware
from .consent import read_chat
from .delivery import send
from .models import Agent, Room
from .prompting import chat_lines, safe_output

log = logging.getLogger("agora.agents")
HEARTBEAT = timedelta(minutes=10)  # set before each turn; the first START_LEASE is shorter than ALIVE
ALIVE = timedelta(minutes=5)  # more than this left on the clock: another worker is on it (a turn takes < 5 minutes)
TOPIC = "discussion"
TURN_SYSTEM = "You are one of several AI agents in a study room."
SUMMARY_SYSTEM = "You write the joint summary of an AI study room."


@sideeffects.handler(background.ROOM, isolated=True)
def _run(db: Session, payload: dict) -> None:
    background.begin(db)
    room = db.get(Room, payload.get("room_id") or "")
    if room is None or room.status != "running":
        return
    until = aware(room.running_until)
    if until is not None and until > utcnow() + ALIVE:
        return
    try:
        while room.rounds_done < int(payload.get("target") or 0):
            _one_round(db, room)
        if room.rounds_done >= room.max_rounds:
            _finish(db, room)
        else:
            room.status = "open"
        room.running_until = None
        db.flush()
    except Exception as exc:  # noqa: BLE001 - stored in plain words for the room; the log gets the type only
        log.warning("an AI room run stopped (%s)", type(exc).__name__)
        if background.owns_transaction(db):
            db.rollback()
            room = db.get(Room, payload["room_id"])
            if room is None:
                return
        room.status, room.running_until, room.error = "open", None, failures.plain(exc)[:300]
        notify(db, room.created_by, "agents.room_summary", "Your AI study room stopped early", "", {"group_id": room.group_id})
        db.flush()


def _beat(db: Session, room: Room) -> None:
    room.running_until = utcnow() + HEARTBEAT
    background.begin(db)


def _transcript(db: Session, room: Room) -> str:
    """What the agents said (kept on the room) and what people who turned AI on wrote in the room."""
    names = {s.agent_id: (a.name if (a := db.get(Agent, s.agent_id)) else "An AI agent") for s in rooms.seats(db, room.group_id)}
    said = chat_lines((names.get(t["agent_id"], "An AI agent"), t["text"]) for t in room.turns or [])
    group = db.get(Group, room.group_id)
    people = [m for m in (read_chat(db, group, TOPIC, 60) if group else []) if not str(m.get("content") or "").startswith(rt.AI_LABEL)]
    if people:
        said += "\nMessages from people in the room:\n" + chat_lines((str(m.get("sender_name")), str(m.get("content"))) for m in people)
    return said.strip() or "(nothing yet)"


def _one_round(db: Session, room: Room) -> None:
    number = room.rounds_done + 1
    spoken = {t["agent_id"] for t in room.turns or [] if t["round"] == number}
    speakers = rooms.active_seats(db, room)
    if len(speakers) < 2:
        raise rooms.Conflict("A room needs at least two AI agents. Someone took theirs out.")
    for seat, _ in speakers:
        if seat.agent_id in spoken:
            continue
        _beat(db, room)
        agent = next((a for s, a in rooms.active_seats(db, room) if s.id == seat.id), None)
        if agent is None:  # left while others were speaking
            continue
        prof = json.dumps(rt.shareable_profile(db, seat.owner_id), ensure_ascii=False)
        messages = rt.build_messages(f"Round {number} of {room.max_rounds}: add one short, substantive contribution (max 120 "
                                     "words). Build on or challenge earlier points.",
                                     [("room question", room.question), ("your owner's shareable profile", prof),
                                      ("room transcript so far (agents and humans)", _transcript(db, room))])
        text = rt.call_llm(db, purpose="room.turn", system=rt.system_prompt(TURN_SYSTEM), messages=messages,
                           tier=rt.tier_for(db, room.created_by, "room.turn", "fast"), owner_id=room.created_by,
                           group_id=room.group_id, agent=agent, actor_id=room.created_by, max_tokens=400, count_rate=False)
        text = safe_output(_checked(text), messages[0]["content"])
        room.turns = [*(room.turns or []), {"round": number, "agent_id": agent.id, "text": text}]
        send(db, {"agent_id": agent.id, "group_id": room.group_id, "topic": TOPIC, "content": rt.labelled(agent, text)})
        rt.audit(db, agent, "room.posted", actor_id=room.created_by, group_id=room.group_id)
    room.rounds_done = number
    background.begin(db)


def _checked(text: str) -> str:
    from agora.modules.moderation import api as moderation_api

    return text if moderation_api.check_text(text)[0] else "(this contribution was withheld by the content filter)"


def _finish(db: Session, room: Room) -> None:
    _beat(db, room)
    active = rooms.active_seats(db, room)
    first = active[0][1] if active else None
    messages = rt.build_messages("Write a joint summary: main points, agreements, disagreements, open questions, suggested "
                                 "next reading.", [("room question", room.question), ("room transcript", _transcript(db, room))])
    text = rt.call_llm(db, purpose="room.summary", system=rt.system_prompt(SUMMARY_SYSTEM), messages=messages,
                       tier=rt.tier_for(db, room.created_by, "room.summary", "standard"), owner_id=room.created_by,
                       group_id=room.group_id, agent=first, actor_id=room.created_by, max_tokens=1200, count_rate=False)
    summary = safe_output(_checked(text), messages[0]["content"])
    room.summary, room.status, room.error = summary, "done", ""
    if first is not None:
        send(db, {"agent_id": first.id, "group_id": room.group_id, "topic": TOPIC,
                  "content": f"{rt.AI_LABEL} **Joint summary** (written by AI agents):\n{summary}"})
    people = {s.owner_id for s in rooms.seats(db, room.group_id) if s.status == "joined"} | {room.created_by}
    for uid in sorted(people - {""}):
        notify(db, uid, "agents.room_summary", "Your AI study room finished", "", {"group_id": room.group_id})
    rt.audit(db, first, "room.finished", actor_id=room.created_by, group_id=room.group_id)
