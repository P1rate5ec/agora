"""What assistants remember of one member's own conversations: they can read it and delete it at any time."""
from __future__ import annotations

import re
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups as core_groups
from agora.core.errors import NotFound

from . import runtime as rt
from .approval_view import iso
from .models import AgentMemory

_ROLE = re.compile(r"(^| \| )(user|assistant): ")
_PURPOSE = re.compile(r"^\[(answer|summarize|papers|quiz|schedule)\] ")


def _mine(user_id: str):
    return AgentMemory.scope.endswith(f":{user_id}", autoescape=True)


def listing(db: Session, user_id: str) -> list[dict]:
    """Newest first: [{id, group_name, private, turns: [{who, text}], earlier, updated_at, kept_until}]."""
    from .lifecycle import KEEP_DAYS

    names = {g.id: g.name for g in core_groups.groups_of(db, user_id)}
    out = []
    for m in db.scalars(select(AgentMemory).where(_mine(user_id)).order_by(AgentMemory.updated_at.desc())):
        if not (m.recent or m.summary):
            continue
        parts = m.scope.split(":")  # runtime.memory_scope
        turns = [{"who": "you" if t.get("role") == "user" else "assistant", "text": _PURPOSE.sub("", str(t.get("content") or ""))}
                 for t in m.recent or []]
        earlier = _ROLE.sub(lambda x: x.group(1) + ("You: " if x.group(2) == "user" else "Assistant: "), m.summary or "")
        out.append({"id": m.id, "group_name": names.get(parts[1] if len(parts) > 1 else "") or "A group you left",
                    "private": len(parts) > 3 and parts[3] == "private", "turns": turns, "earlier": earlier,
                    "updated_at": iso(m.updated_at), "kept_until": iso(m.updated_at + timedelta(days=KEEP_DAYS["memory"]))})
    return out


def forget_one(db: Session, user_id: str, memory_id: str) -> None:
    row = db.scalar(select(AgentMemory).where(AgentMemory.id == memory_id, _mine(user_id)))
    if row is None:
        raise NotFound("this is already forgotten")
    db.delete(row)
    db.flush()
    rt.audit(db, None, "memory.cleared", actor_id=user_id, owner_id=user_id, detail={"count": 1})


def forget_all(db: Session, user_id: str) -> int:
    n = rt.forget_member(db, user_id)
    rt.audit(db, None, "memory.cleared", actor_id=user_id, owner_id=user_id, detail={"count": n})
    return n
