"""Switching AI off, leaving Agora, exporting, and how long things are kept."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.core.models import Group

from . import approvals, identity, rooms
from . import runtime as rt
from .approval_view import iso
from .models import (
    Agent,
    AgentMemory,
    AgentSettings,
    Approval,
    AuditLog,
    Brief,
    Budget,
    BudgetCounter,
    Prescreen,
    RateHit,
    Room,
    RoomSeat,
    Usage,
)

log = logging.getLogger("agora.agents")

# How long each kind of row is kept, in days (README "How long things are kept").
KEEP_DAYS = {"brief": 90, "prescreen": 180, "memory": 90, "approval": 90, "audit": 365, "usage": 400, "counter": 70, "rate": 2}


def _my_agents(db: Session, user_id: str) -> list[Agent]:
    return list(db.scalars(select(Agent).where(Agent.owner_user_id == user_id)))


def ai_switched_off(db: Session, user_id: str) -> None:
    """The member turned AI off: their agent leaves its rooms, waiting drafts are cancelled and what assistants remember
    of their questions is deleted. Finished briefs and reports are theirs and stay until they or retention delete them."""
    rooms.leave_all(db, user_id)
    approvals.cancel_pending(db, user_id, [a.id for a in _my_agents(db, user_id)])
    rt.forget_member(db, user_id)


def owner_inactive(db: Session, user_id: str) -> None:
    """Audit N17: a deactivated, banned or leaving member's personal agents stop (turning AI on again later creates a
    fresh agent; nothing runs in their name meanwhile)."""
    rooms.leave_all(db, user_id)
    for a in _my_agents(db, user_id):
        a.enabled = False
    db.flush()


def erase_user(db: Session, user_id: str) -> None:
    """Account deletion: everything about the person goes; the audit trail and usage totals stay without a name."""
    rooms.leave_all(db, user_id)
    agents = _my_agents(db, user_id)
    ids = [a.id for a in agents]
    for a in agents:
        identity.retire(db, a)
    if ids:
        db.execute(delete(AgentMemory).where(AgentMemory.agent_id.in_(ids)))
        for room in db.scalars(select(Room).join(RoomSeat, RoomSeat.group_id == Room.group_id).where(RoomSeat.owner_id == user_id)):
            room.turns = [t for t in room.turns or [] if t.get("agent_id") not in ids]
    rt.forget_member(db, user_id)
    own_rooms = list(db.scalars(select(Room.group_id).where(Room.created_by == user_id)))
    if own_rooms:
        db.execute(delete(RoomSeat).where(RoomSeat.group_id.in_(own_rooms)))
        db.execute(delete(Room).where(Room.group_id.in_(own_rooms)))
    for model, col in ((RoomSeat, RoomSeat.owner_id), (AgentSettings, AgentSettings.user_id), (Approval, Approval.owner_id),
                       (Brief, Brief.owner_id)):
        db.execute(delete(model).where(col == user_id))
    db.execute(delete(Prescreen).where((Prescreen.user_a == user_id) | (Prescreen.user_b == user_id)))
    for model in (Budget, BudgetCounter):
        db.execute(delete(model).where(model.scope_type == "owner", model.scope_id == user_id))
    db.execute(delete(RateHit).where(RateHit.key.in_([f"owner:{user_id}", *[f"agent:{i}" for i in ids]])))
    db.execute(update(Usage).where(Usage.owner_id == user_id).values(owner_id=None, group_id=func.coalesce(Usage.group_id, "erased")))
    db.execute(update(AuditLog).where(AuditLog.owner_id == user_id).values(owner_id=None))
    db.execute(update(AuditLog).where(AuditLog.actor_id == user_id).values(actor_id=None))
    db.flush()
    for row in list(db.identity_map.values()):  # only this module's rows: other modules may be mid-erasure
        if type(row).__module__.startswith("agora.modules.agents."):
            db.expire(row)


def purge_expired(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Daily job `agents.purge_expired` (runs even while the module is off): retention. Only this module's own rows."""
    now = now or utcnow()
    cut = {k: now - timedelta(days=d) for k, d in KEEP_DAYS.items()}
    out: dict[str, int] = {}

    def gone(what: str, model, *cond) -> None:
        out[what] = db.execute(delete(model).where(*cond).execution_options(synchronize_session=False)).rowcount or 0

    out["approvals_expired"] = db.execute(update(Approval).where(Approval.status == "pending", Approval.expires_at <= now)
                                          .values(status="expired").execution_options(synchronize_session=False)).rowcount or 0
    # Granted ones stay as proof of what a person agreed to, without the text; the others go.
    gone("approvals", Approval, Approval.status.in_(("expired", "rejected")), Approval.updated_at < cut["approval"])
    for a in db.scalars(select(Approval).where(Approval.status == "approved", Approval.decided_at < cut["approval"])):
        if (a.payload or {}).get("text"):
            a.payload = {k: v for k, v in a.payload.items() if k != "text"}
            out["approvals_blanked"] = out.get("approvals_blanked", 0) + 1
    gone("briefs", Brief, Brief.created_at < cut["brief"])
    gone("prescreens", Prescreen, Prescreen.created_at < cut["prescreen"])
    gone("memory", AgentMemory, AgentMemory.updated_at < cut["memory"])
    gone("audit", AuditLog, AuditLog.created_at < cut["audit"])
    gone("usage", Usage, Usage.created_at < cut["usage"])
    gone("counters", BudgetCounter, BudgetCounter.created_at < cut["counter"])
    gone("rate_hits", RateHit, RateHit.created_at < cut["rate"])
    db.flush()
    return out


def export_user_data(db: Session, user_id: str) -> dict:
    """For the account export: this member's settings, agents, what is remembered of them, drafts, briefs, their own
    side of pre-screens, rooms, use and audit trail. Never another member's report."""
    s = rt.settings_or_none(db, user_id)
    agents = _my_agents(db, user_id)
    ids = [a.id for a in agents]

    def rows(stmt):
        return db.execute(stmt).scalars().all()

    mem = rows(select(AgentMemory).where(AgentMemory.agent_id.in_(ids) | AgentMemory.scope.endswith(f":{user_id}", autoescape=True)))
    seat = {x.group_id: x.status for x in rows(select(RoomSeat).where(RoomSeat.owner_id == user_id))}
    my_rooms = rows(select(Room).where((Room.created_by == user_id) | Room.group_id.in_(list(seat))))
    return {
        "settings": {"ai_opt_in": s.ai_opt_in, "allow_prescreen": s.allow_prescreen, "allow_rooms": s.allow_rooms,
                     "shareable_fields": s.shareable_fields, "tiers": s.tiers} if s else None,
        "agents": [{"id": a.id, "kind": a.kind, "name": a.name, "enabled": a.enabled} for a in agents],
        "memory": [{"agent_id": m.agent_id, "scope": m.scope, "summary": m.summary, "recent": m.recent} for m in mem],
        "approvals": [{"id": a.id, "action": a.action, "status": a.status, "payload": a.payload}
                      for a in rows(select(Approval).where(Approval.owner_id == user_id))],
        "briefs": [{"id": b.id, "period": b.period, "text": b.text, "at": iso(b.created_at)}
                   for b in rows(select(Brief).where(Brief.owner_id == user_id))],
        "prescreens": [{"id": p.id, "with": p.user_b if p.user_a == user_id else p.user_a,
                        "report": p.report_a if p.user_a == user_id else p.report_b}
                       for p in rows(select(Prescreen).where((Prescreen.user_a == user_id) | (Prescreen.user_b == user_id)))],
        "rooms": [{"group_id": r.group_id, "created_by_me": r.created_by == user_id, "my_seat": seat.get(r.group_id),
                   "question": r.question if r.created_by == user_id or seat.get(r.group_id) == "joined" else None,
                   "my_agent_said": [t["text"] for t in r.turns or [] if t.get("agent_id") in ids]} for r in my_rooms],
        "usage": [{"purpose": u.purpose, "model": u.model, "tokens": u.input_tokens + u.output_tokens,
                   "cost_usd": u.cost_usd, "at": iso(u.created_at)} for u in rows(select(Usage).where(Usage.owner_id == user_id))],
        "audit": [{"action": a.action, "agent_id": a.agent_id, "at": iso(a.created_at)}
                  for a in rows(select(AuditLog).where((AuditLog.owner_id == user_id) | (AuditLog.actor_id == user_id)))],
    }


# ---- the audit trail in plain words -------------------------------------------------------------------------------
LABELS = {
    "agent.created": "AI agent set up", "agent.renamed": "AI agent renamed", "agent.removed": "AI agent removed",
    "settings.updated": "AI settings changed", "memory.cleared": "What assistants remembered was deleted", "llm.call": "AI wrote something", "llm.failed": "AI could not answer",
    "assistant.enabled": "Group assistant turned on", "assistant.disabled": "Group assistant turned off",
    "assistant.posted": "Group assistant replied in the group", "assistant.dm": "Group assistant replied privately",
    "assistant.withheld": "A reply was withheld by the content filter", "assistant.loop_guard": "Group assistant stopped a loop",
    "assistant.find_papers": "Group assistant looked up papers", "personal.brief": "Catch-up brief written",
    "personal.suggest_people": "People suggested", "approval.created": "Draft put up for your approval",
    "approval.approved": "You approved a draft", "approval.rejected": "You rejected a draft",
    "approval.executed": "An approved draft was sent", "prescreen.done": "Pre-screen finished",
    "room.created": "AI study room opened", "room.joined": "AI agent joined a room", "room.left": "AI agent left a room",
    "room.declined": "AI room invitation declined", "room.posted": "AI agent spoke in a room", "room.finished": "AI study room finished",
}


def audit_rows(db: Session, user_id: str, limit: int = 200) -> list[dict]:
    from agora.core import groups as core_groups

    rows = db.scalars(select(AuditLog).where((AuditLog.owner_id == user_id) | (AuditLog.actor_id == user_id))
                      .order_by(AuditLog.created_at.desc()).limit(limit)).all()
    agents = {a.id: a.name for a in db.scalars(select(Agent).where(Agent.id.in_({r.agent_id for r in rows if r.agent_id})))}
    mine = {g.id: g.name for g in core_groups.groups_of(db, user_id)}
    return [{"action": r.action, "action_label": LABELS.get(r.action, "AI activity"), "agent_id": r.agent_id,
             "agent_name": agents.get(r.agent_id or ""), "group_id": r.group_id, "group_name": mine.get(r.group_id or ""),
             "detail": r.detail, "at": iso(r.created_at)} for r in rows]


def audit_summary(db: Session, group_id: str) -> list[dict]:
    """[{agent_id, agent_name, actions, count, first_at, last_at}]: what AI did in one group, metadata only."""
    if db.get(Group, group_id) is None:
        return []
    rows = db.execute(select(AuditLog.agent_id, AuditLog.action, func.count(AuditLog.id), func.min(AuditLog.created_at),
                             func.max(AuditLog.created_at))
                      .where(AuditLog.group_id == group_id, AuditLog.agent_id.is_not(None), AuditLog.action != "llm.failed")
                      .group_by(AuditLog.agent_id, AuditLog.action)).all()
    out: dict[str, dict] = {}
    for agent_id, action, n, first, last in rows:
        agent = db.get(Agent, agent_id)
        r = out.setdefault(agent_id, {"agent_id": agent_id, "agent_name": agent.name if agent else "AI agent", "actions": [],
                                      "count": 0, "first_at": iso(first), "last_at": iso(last)})
        r["actions"].append(LABELS.get(action, action))
        r["count"] += n
        r["first_at"], r["last_at"] = min(r["first_at"], iso(first)), max(r["last_at"], iso(last))
    return sorted(out.values(), key=lambda r: r["agent_name"])

