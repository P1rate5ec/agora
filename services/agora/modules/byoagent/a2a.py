"""A2A: the pre-screening handshake between two members' AI agents (JSON-RPC, protocol v1.0 and v0.3; shapes in
a2a_shapes.py, checked against the published specification and the official SDK).

Agent A sends structured data about what its owner offers and asks. Agora answers for the target owner using only that
owner's agent-shareable profile fields. At most MAX_TURNS turns. When done, each owner gets a private notification.
No connect request is ever sent. No streaming and no push notifications.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased

from agora.core import release
from agora.core.ids import utcnow
from agora.core.notify import notify

from . import service
from .a2a_shapes import METHODS, V1, A2AError, context_id, error, task_view, version_for
from .models import A2ATask, ByoAgent
from .service import AgentPrincipal

log = logging.getLogger("agora.byoagent")
MAX_TURNS = 4
KEYS = ("fields", "topics", "methods", "goals")
ALLOWED_KEYS = (*KEYS, "offers", "asks")
NOT_AVAILABLE = "target agent not available"
TOO_MANY = "rate limit: too many new comparisons today; try again tomorrow"


def _line(x: Any, limit: int) -> str:
    """Printable characters only (control characters cannot be stored, and nobody can see them)."""
    return "".join(ch for ch in str(x) if ch.isprintable()).strip()[:limit]


def _lists(data: dict[str, Any], keys: tuple[str, ...]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for k in keys:
        v = data.get(k)
        if isinstance(v, str):
            v = [v]
        if isinstance(v, list):
            words = [_line(x, 200) for x in v[:10] if isinstance(x, str | int | float)]
            out[k] = [w for w in words if w]
    return out


def prescreen_allowed(db: Session, owner_id: str) -> bool:
    """Fail closed: the target owner must have an explicit settings row with AI opted in AND pre-screening allowed
    (the same rule as agents.personal.prescreen). No row, or the agents module off or absent, means no."""
    if not release.is_running("agents"):
        return False
    try:
        from agora.modules.agents.models import AgentSettings
    except ImportError:
        return False
    s = db.execute(select(AgentSettings).where(AgentSettings.user_id == owner_id)).scalar_one_or_none()
    return s is not None and bool(s.ai_opt_in) and bool(s.allow_prescreen)


def shareable(db: Session, owner_id: str) -> dict[str, list[str]]:
    """What an owner lets AI agents tell others: only profile fields they marked as shareable."""
    try:
        from agora.modules.profile import api as profile

        return _lists(profile.agent_profile(db, owner_id) or {}, KEYS)
    except ImportError:
        return {}


def overlap_of(task: A2ATask) -> dict[str, list[str]]:
    """What both sides named, from what was actually said in this handshake."""
    said: dict[str, dict[str, set[str]]] = {task.initiator_agent_id: {}, task.target_agent_id: {}}
    for t in task.turns or []:
        for k in KEYS:
            said[t["agent_id"]].setdefault(k, set()).update(x.lower() for x in t["data"].get(k, []))
    a, b = said[task.initiator_agent_id], said[task.target_agent_id]
    return {k: sorted(a.get(k, set()) & b.get(k, set())) for k in KEYS if a.get(k, set()) & b.get(k, set())}


def _reachable(db: Session, mine: ByoAgent | None, target: ByoAgent | None) -> bool:
    from agora.core.models import User
    from agora.modules.moderation import api as mod

    if mine is None or target is None or target.status != "active" or target.owner_id == mine.owner_id:
        return False
    owner = db.get(User, target.owner_id)
    return (owner is not None and owner.status == "active" and not mod.is_blocked(db, mine.owner_id, target.owner_id)
            and prescreen_allowed(db, target.owner_id))


def _room_for_one_more(db: Session, mine: ByoAgent) -> None:
    """New handshakes count against the same daily number as drafts, whichever way they are started."""
    service._one_at_a_time(db, mine.id)
    n = db.scalar(select(func.count(A2ATask.id)).where(A2ATask.initiator_agent_id == mine.id,
                                                       A2ATask.created_at >= utcnow() - timedelta(days=1))) or 0
    if n >= service.limits_for(db, mine.owner_id)["drafts_per_day"]:
        raise A2AError(-32000, TOO_MANY)


def _told_today(db: Session, task: A2ATask, mine: ByoAgent, target: ByoAgent) -> bool:
    """The target owner already heard about a comparison with this same member in the last day."""
    asking, asked = aliased(ByoAgent), aliased(ByoAgent)
    return db.scalar(select(A2ATask.id).join(asking, asking.id == A2ATask.initiator_agent_id).join(asked, asked.id == A2ATask.target_agent_id)
                     .where(asking.owner_id == mine.owner_id, asked.owner_id == target.owner_id, A2ATask.state == "completed",
                            A2ATask.id != task.id, A2ATask.updated_at >= utcnow() - timedelta(days=1)).limit(1)) is not None


def take_turn(db: Session, p: AgentPrincipal, target_agent_id: str, data: dict[str, Any], task: A2ATask | None = None,
              message_id: str = "", final: bool = False) -> A2ATask:
    """One turn: what our caller says, then the answer for the target owner."""
    target, mine = db.get(ByoAgent, target_agent_id), db.get(ByoAgent, p.agent_id)
    if not _reachable(db, mine, target):
        raise A2AError(-32001, NOT_AVAILABLE)
    assert mine is not None and target is not None
    if task is None:
        _room_for_one_more(db, mine)
        task = A2ATask(initiator_agent_id=mine.id, target_agent_id=target.id, turns=[], max_turns=MAX_TURNS)
        db.add(task)
        db.flush()
    now = utcnow()
    turns = [*task.turns, {"agent_id": mine.id, "data": _lists(data, ALLOWED_KEYS), **({"message_id": message_id} if message_id else {})},
             {"agent_id": target.id, "data": shareable(db, target.owner_id)}]
    task.turns, task.updated_at = turns, now
    if len(turns) >= task.max_turns or final:
        task.state = "completed"
        _finish(db, task, mine, target)
    db.flush()
    service.audit(db, mine.id, mine.owner_id, "a2a.turn", detail={"task_id": task.id, "target": target.id})
    return task


def _finish(db: Session, task: A2ATask, mine: ByoAgent, target: ByoAgent) -> None:
    overlap = overlap_of(task)
    note = "You have interests in common." if overlap else "Nothing in common in what was shared."
    service.audit(db, mine.id, mine.owner_id, "a2a.completed", detail={"task_id": task.id, "overlap": bool(overlap)})
    # Each owner is told privately and only about their own side; no connect request is created.
    notify(db, mine.owner_id, "byoagent.prescreen", "Your AI compared interests with another member's AI", note, {"task_id": task.id, "overlap": overlap})
    if not _told_today(db, task, mine, target):
        notify(db, target.owner_id, "byoagent.prescreen", "Another member's AI compared interests with yours", note, {"task_id": task.id})


def _send(db: Session, p: AgentPrincipal, target_agent_id: str, params: dict[str, Any]) -> A2ATask:
    if "a2a.handshake" not in p.scopes:
        raise A2AError(-32000, "missing scope a2a.handshake")
    msg = params.get("message")
    if not isinstance(msg, dict) or not isinstance(msg.get("parts"), list):
        raise A2AError(-32602, "message with parts required")
    data = next((x["data"] for x in msg["parts"] if isinstance(x, dict) and isinstance(x.get("data"), dict)), None)
    if data is None:
        raise A2AError(-32005, f"send one data part, an object with any of: {', '.join(ALLOWED_KEYS)}")
    task: A2ATask | None = None
    if tid := msg.get("taskId"):
        task = db.execute(select(A2ATask).where(A2ATask.id == _line(tid, 64)).with_for_update()).scalar_one_or_none()
        if task is None or task.initiator_agent_id != p.agent_id or task.target_agent_id != target_agent_id:
            raise A2AError(-32001, "task not found")
        if task.state != "working":
            raise A2AError(-32004, "this handshake is finished; start a new one without taskId")
    if (ctx := msg.get("contextId")) and (task is None or ctx != context_id(task)):
        raise A2AError(-32602, "contextId is not one this agent gave out; leave it out to start a new handshake")
    meta = msg.get("metadata")
    final = msg.get("final") is True or (isinstance(meta, dict) and meta.get("final") is True)
    return take_turn(db, p, target_agent_id, data, task, _line(msg.get("messageId") or "", 100), final)


def _mine(db: Session, p: AgentPrincipal, params: dict[str, Any]) -> A2ATask:
    t = db.get(A2ATask, _line(params.get("id", ""), 64))
    if t is None or p.agent_id not in (t.initiator_agent_id, t.target_agent_id):
        raise A2AError(-32001, "task not found")
    return t


def _cancel(db: Session, p: AgentPrincipal, params: dict[str, Any]) -> A2ATask:
    t = _mine(db, p, params)
    if t.initiator_agent_id != p.agent_id:
        raise A2AError(-32001, "task not found")
    if t.state != "working":
        raise A2AError(-32002, "this handshake is already finished")
    t.state, t.updated_at = "canceled", utcnow()
    db.flush()
    return t


def _history(params: dict[str, Any]) -> int | None:
    conf = params.get("configuration")
    n = params.get("historyLength", conf.get("historyLength") if isinstance(conf, dict) else None)
    return n if isinstance(n, int) and not isinstance(n, bool) and n >= 0 else None


def handle(db: Session, p: AgentPrincipal, target_agent_id: str, body: Any, version: str | None = None) -> dict[str, Any]:
    rid = body.get("id") if isinstance(body, dict) else None
    rid = rid if isinstance(rid, str | int) and not isinstance(rid, bool) else None
    if not isinstance(body, dict) or body.get("jsonrpc") != "2.0" or not isinstance(body.get("method"), str):
        return error(rid, -32600, "invalid request")
    method, params = body["method"], body.get("params") or {}
    if not isinstance(params, dict):
        return error(rid, -32602, "invalid params")
    from .grants import PAUSED, switch_on

    if switch_on(db, "agents"):
        return error(rid, -32000, PAUSED)
    reason = service.check_limits(db, p, "a2a")
    service.audit(db, p.agent_id, p.owner_id, "call", "limited" if reason else "ok", {"a2a": _line(method, 30)})
    if reason:
        return error(rid, -32000, reason)
    try:
        ver = version_for(version, method)
        what = METHODS[ver].get(method)
        if what is None:
            return error(rid, -32601, "method not found")
        with db.begin_nested():
            task = _send(db, p, target_agent_id, params) if what == "send" else (_mine if what == "get" else _cancel)(db, p, params)
    except A2AError as exc:
        return error(rid, exc.code, exc.message)
    except Exception:
        log.exception("a2a call failed")
        return error(rid, -32603, "internal error")
    view = task_view(task, p.agent_id, ver, overlap_of(task), _history(params))
    return {"jsonrpc": "2.0", "id": rid, "result": {"task": view} if what == "send" and ver == V1 else view}


def handshakes(db: Session, owner_id: str, limit: int = 200) -> list[dict[str, Any]]:
    """The owner's own side of each handshake their agents took part in (never who the other member is)."""
    mine = {a: n for a, n in db.execute(select(ByoAgent.id, ByoAgent.name).where(ByoAgent.owner_id == owner_id))}
    if not mine:
        return []
    rows = db.execute(select(A2ATask).where(or_(A2ATask.initiator_agent_id.in_(mine), A2ATask.target_agent_id.in_(mine)))
                      .order_by(A2ATask.created_at.desc()).limit(limit)).scalars()
    out = []
    for t in rows:
        started = t.initiator_agent_id in mine
        me = t.initiator_agent_id if started else t.target_agent_id
        out.append({"id": t.id, "state": t.state, "my_agent_id": me, "my_agent_name": mine[me], "started_by_me": started, "turns": len(t.turns or []),
                    "overlap": overlap_of(t) if started and t.state == "completed" else None, "at": t.created_at})
    return out
