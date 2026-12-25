"""HTTP routes for AI agents, mounted at /v1/agents."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_human, require_member_human
from agora.core.db import get_db
from agora.core.errors import BadRequest, NotFound
from agora.core.ids import utcnow
from agora.core.savedroute import SavedRoute
from agora.fieldlimits import ID, ITEMS, TEXT, Text
from agora.modules.staffaudit import api as staffaudit

from . import approvals as approval_rules
from . import assistant, gateway, lifecycle, memory_view, people, personal, prescreens, rooms, usage
from . import runtime as rt
from .approval_view import iso
from .models import Approval, Brief, RoomSeat

router = APIRouter(prefix="/agents", tags=["agents"], route_class=SavedRoute)  # saves before it answers


# What a member can choose a stronger or cheaper AI for (settings `tiers`), with the default.
TIER_CHOICES = {"assistant.answer": ("Group assistant: answers", "standard"), "assistant.summarize": ("Group assistant: summaries", "fast"),
                "personal.brief": ("Catch-up briefs", "standard"), "personal.draft_post": ("Post drafts", "standard"),
                "personal.draft_intro_note": ("Intro notes", "standard"), "room.turn": ("AI rooms: turns", "fast"),
                "room.summary": ("AI rooms: summary", "standard")}


class SettingsIn(BaseModel):
    ai_opt_in: bool | None = None
    allow_prescreen: bool | None = None
    allow_rooms: bool | None = None
    shareable_fields: list[Text] | None = Field(None, max_length=ITEMS)
    tiers: dict[str, Literal["fast", "standard", "deep"]] | None = Field(None, max_length=20)


def _settings_out(db: Session, s) -> dict:
    shared = rt.shareable_profile(db, s.user_id)
    tiers = s.tiers or {}
    return {"ai_opt_in": s.ai_opt_in, "allow_prescreen": s.allow_prescreen, "allow_rooms": s.allow_rooms,
            "shareable_fields": s.shareable_fields or [], "tiers": tiers,
            "shared_fields": sorted(k for k, v in shared.items() if v and k != "display_name"),
            "tier_choices": [{"key": k, "label": label, "tier": tiers.get(k, default)} for k, (label, default) in TIER_CHOICES.items()]}


@router.get("/overview")
def overview(p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    """What waits for me, in one call."""
    agent = personal.get_personal(db, p.user_id)
    pending = db.scalar(select(func.count(Approval.id)).where(Approval.owner_id == p.user_id, Approval.status == "pending",
                                                              Approval.expires_at > utcnow())) or 0
    asked = db.scalar(select(func.count(RoomSeat.id)).where(RoomSeat.owner_id == p.user_id, RoomSeat.status == "invited")) or 0
    return {"ai_opt_in": rt.has_opted_in(db, p.user_id), "personal_agent": _agent_out(agent) if agent else None,
            "pending_approvals": pending, "room_invites": len(rooms.invites(db, p.user_id)) if asked else 0,
            "usage": usage.plain(db, "owner", p.user_id), "notice": _why_not(db)}


def _why_not(db: Session) -> str | None:
    """Why no AI answers for anyone right now, in one sentence, or None."""
    if gateway.agents_paused(db):
        return "AI features are paused right now. Please try again later."
    try:
        gateway.check_provider_policy(False)
    except gateway.ProviderRefused as exc:
        return str(exc.detail)
    return None


@router.get("/settings")
def get_settings(p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return _settings_out(db, rt.get_settings_row(db, p.user_id))


@router.put("/settings")
def put_settings(body: SettingsIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    if set(body.tiers or {}) - set(TIER_CHOICES):
        raise BadRequest("unknown AI feature")
    s = rt.get_settings_row(db, p.user_id)
    was_on = s.ai_opt_in
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(s, k, v)
    db.flush()
    if was_on and not s.ai_opt_in:
        lifecycle.ai_switched_off(db, p.user_id)
    rt.audit(db, None, "settings.updated", actor_id=p.user_id, owner_id=p.user_id, detail={"fields": list(body.model_dump(exclude_none=True))})
    return _settings_out(db, s)


@router.get("/usage")
def my_usage(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return {"budget": rt.budget_for(db, "owner", p.user_id), "used": rt.usage_totals(db, "owner", p.user_id),
            "plain": usage.plain(db, "owner", p.user_id)}


class BudgetIn(BaseModel):
    daily_tokens: int | None = Field(default=None, ge=0, le=2_000_000_000)
    monthly_tokens: int | None = Field(default=None, ge=0, le=2_000_000_000)
    daily_usd: float | None = Field(default=None, ge=0, le=100_000, allow_inf_nan=False)
    monthly_usd: float | None = Field(default=None, ge=0, le=100_000, allow_inf_nan=False)


SHARED_SCOPES = {"system": "system", "global": "all"}  # these exist once


def _scope_id(scope_type: str, scope_id: str) -> str:
    if scope_id != SHARED_SCOPES.get(scope_type, scope_id):
        raise NotFound("no such AI limit")
    return scope_id


@router.get("/budgets/{scope_type}/{scope_id}")
def read_budget(scope_type: Literal["owner", "group", "system", "global"], scope_id: str, p: Principal = Depends(staffaudit.admin_human),
                db: Session = Depends(get_db)):
    """Admin: the AI limits of one member, one group, Agora's own jobs ("system/system") or everything together
    ("global/all"), and what was used today and this month."""
    _scope_id(scope_type, scope_id)
    staffaudit.record(db, p, "agents.budget_view", [scope_id] if scope_type == "owner" else [], (f"budget_{scope_type}", scope_id))
    return {"budget": rt.budget_for(db, scope_type, scope_id), "used": rt.usage_totals(db, scope_type, scope_id),
            "plain": usage.plain(db, scope_type, scope_id)}


@router.put("/budgets/{scope_type}/{scope_id}")
def put_budget(scope_type: Literal["owner", "group", "system", "global"], scope_id: str, body: BudgetIn, p: Principal = Depends(staffaudit.admin_human),
               db: Session = Depends(get_db)):
    _scope_id(scope_type, scope_id)
    staffaudit.record(db, p, "agents.set_budget", [scope_id] if scope_type == "owner" else [], (f"budget_{scope_type}", scope_id))
    return rt.set_budget(db, scope_type, scope_id, **body.model_dump())


@router.get("/audit")
def my_audit(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return lifecycle.audit_rows(db, p.user_id)


# ---------- what assistants remember of me ----------

@router.get("/memory")
def my_memory(p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    """What group assistants remember of my own questions to them, by group."""
    return memory_view.listing(db, p.user_id)


@router.delete("/memory")
def clear_memory(p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return {"cleared": memory_view.forget_all(db, p.user_id)}


@router.delete("/memory/{memory_id}", status_code=204)
def clear_one_memory(memory_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> None:
    memory_view.forget_one(db, p.user_id, memory_id)


# ---------- group assistant ----------

class AssistantIn(BaseModel):
    enabled: bool = True


@router.get("/groups/{group_id}/assistant")
def assistant_state(group_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    """Is the assistant on, what does it read, how does it reply (members of the group)."""
    return assistant.state(db, group_id, p.user_id)


@router.post("/groups/{group_id}/assistant")
def set_assistant(group_id: str, body: AssistantIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return assistant.set_assistant(db, group_id, p.user_id, body.enabled)


class AskIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    topic: str | None = Field(None, max_length=TEXT)
    post: bool = False


@router.post("/groups/{group_id}/ask")
def ask(group_id: str, body: AskIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return assistant.ask(db, group_id, p.user_id, body.text, body.topic or None, body.post)


# ---------- personal agent ----------

class PersonalIn(BaseModel):
    name: str | None = Field(default=None, max_length=80)


class RenameIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)


def _agent_out(a) -> dict:
    return {"id": a.id, "user_id": a.user_id, "kind": a.kind, "name": a.name, "enabled": a.enabled}


@router.post("/personal")
def create_personal(body: PersonalIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return _agent_out(personal.create_personal(db, p.user_id, body.name))


@router.get("/personal")
def get_personal(p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    a = personal.get_personal(db, p.user_id)
    if a is None:
        raise NotFound("you have no personal agent yet")
    return _agent_out(a)


@router.patch("/personal")
def rename_personal(body: RenameIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return _agent_out(personal.rename(db, p.user_id, body.name))


@router.delete("/personal", status_code=204)
def remove_personal(p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> None:
    personal.remove(db, p.user_id)


class BriefIn(BaseModel):
    period: Literal["daily", "weekly"] = "weekly"


def _brief_out(b: Brief, full: bool = True) -> dict:
    base = {"id": b.id, "period": b.period, "groups": len(b.group_ids or []), "created_at": iso(b.created_at), "label": rt.AI_LABEL}
    return base | ({"brief": b.text} if full else {"preview": " ".join(b.text.split())[:160]})


@router.post("/personal/brief")
def brief(body: BriefIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    row = personal.brief(db, p.user_id, body.period)
    if row is None:
        return {"id": None, "period": body.period, "groups": 0, "created_at": None, "label": rt.AI_LABEL,
                "brief": "Nothing new that your AI may read. It reads only groups that allow AI, and only messages from "
                         "members who turned AI on."}
    return _brief_out(row)


@router.get("/personal/briefs")
def briefs(p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    rows = db.scalars(select(Brief).where(Brief.owner_id == p.user_id).order_by(Brief.created_at.desc()).limit(50))
    return [_brief_out(b, full=False) for b in rows]


@router.get("/personal/briefs/{brief_id}")
def get_brief(brief_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return _brief_out(personal.my_brief(db, p.user_id, brief_id))


@router.delete("/personal/briefs/{brief_id}", status_code=204)
def delete_brief(brief_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> None:
    db.delete(personal.my_brief(db, p.user_id, brief_id))


@router.get("/personal/draft-groups")
def draft_groups(p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    """Groups a post draft is allowed in, by name."""
    return personal.draft_groups(db, p.user_id)


class DraftIn(BaseModel):
    kind: Literal["post", "intro_note"]
    instructions: str = Field(default="", max_length=4000)
    group_id: str | None = Field(None, max_length=ID)
    topic: str | None = Field(None, max_length=TEXT)
    target_user_id: str | None = Field(None, max_length=ID)


def _approval_out(db: Session, a: Approval) -> dict:
    """The shared approval view, plus the raw payload for the one draft just made or decided."""
    return {**approval_rules.public_view(db, a), "payload": a.payload}


@router.post("/personal/drafts")
def draft(body: DraftIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return _approval_out(db, personal.draft(db, p.user_id, body.kind, body.instructions, body.group_id, body.target_user_id, body.topic))


@router.get("/personal/suggestions")
def suggestions(p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return personal.suggest_people(db, p.user_id)


@router.get("/approvals")
def approvals(status: Literal["pending", "approved", "rejected", "expired", "all"] = "pending", p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    """What my AI agents want to do in my name, newest first."""
    return approval_rules.listing(db, p.user_id, None if status == "all" else status)


class DecideIn(BaseModel):
    text: str | None = Field(default=None, max_length=8000)


@router.post("/approvals/{approval_id}/approve")
def approve(approval_id: str, body: DecideIn | None = None, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    """Do it, once, as shown. Spending money needs an adult (18+)."""
    approval_rules.require_adult_to_spend(db, p, approval_id)
    done = personal.decide(db, p.user_id, approval_id, True, body.text if body else None)
    if (why := approval_rules.not_done(db, approval_id)) is not None:
        raise BadRequest(why)  # rolls back: the draft stays waiting instead of being used up
    return _approval_out(db, done)


@router.post("/approvals/{approval_id}/reject")
def reject(approval_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return _approval_out(db, personal.decide(db, p.user_id, approval_id, False))


# ---------- pre-screening ----------

class PrescreenIn(BaseModel):
    other_user_id: str = Field(max_length=ID)
    turns: int = Field(default=prescreens.MAX_PRESCREEN_TURNS, ge=2, le=prescreens.MAX_PRESCREEN_TURNS)


@router.post("/prescreen")
def prescreen(body: PrescreenIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    """Starts in the background: poll GET /prescreen/{id} while status is "running"."""
    return prescreens.view(db, prescreens.start(db, p.user_id, body.other_user_id, body.turns), p.user_id)


@router.get("/prescreens")
def my_prescreens(p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return [prescreens.view(db, ps, p.user_id, full=False) for ps in prescreens.mine(db, p.user_id)]


@router.get("/prescreen/candidates")
def prescreen_candidates(q: str = Query("", max_length=TEXT), p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    """People I know whose AI agent takes part in pre-screening, by name."""
    return people.candidates(db, p.user_id, "prescreen", q)


@router.get("/prescreen/{prescreen_id}")
def get_prescreen(prescreen_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return prescreens.view(db, prescreens.get(db, p.user_id, prescreen_id), p.user_id)


# ---------- AI study rooms ----------

class RoomIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    question: str = Field(min_length=1, max_length=4000)
    user_ids: list[Text] = Field(default_factory=list, max_length=rooms.MAX_AGENTS)
    include_mine: bool = True
    agent_ids: list[Text] = Field(default_factory=list, max_length=rooms.MAX_AGENTS)
    max_rounds: int = Field(default=3, ge=1, le=rooms.MAX_ROUNDS)


@router.post("/rooms")
def create_room(body: RoomIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    """Everybody else's agent is asked for, never taken: it joins when its owner accepts."""
    room = rooms.create_room(db, p.user_id, body.name, body.question, body.agent_ids, body.max_rounds, body.user_ids, body.include_mine)
    return rooms.view(db, room, p.user_id)


@router.get("/rooms")
def my_rooms(p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return [rooms.view(db, r, p.user_id, full=False) for r in rooms.my_rooms(db, p.user_id)]


@router.get("/rooms/candidates")
def room_candidates(q: str = Query("", max_length=TEXT), p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    """People I know whose AI agent may be asked into a room, by name."""
    return people.candidates(db, p.user_id, "rooms", q)


@router.get("/rooms/invites")
def room_invites(p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    """Rooms asking for my agent."""
    return rooms.invites(db, p.user_id)


@router.post("/rooms/{group_id}/accept")
def accept_room(group_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)):
    """Let my agent join this one room."""
    return {"group_id": group_id, "my_seat": rooms.accept(db, group_id, p.user_id).status}


@router.post("/rooms/{group_id}/decline")
def decline_room(group_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    return {"group_id": group_id, "my_seat": rooms.step_out(db, group_id, p.user_id).status}


@router.post("/rooms/{group_id}/leave")
def leave_room(group_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    """Take my agent out of the room."""
    return {"group_id": group_id, "my_seat": rooms.step_out(db, group_id, p.user_id).status}


class RunIn(BaseModel):
    rounds: int = Field(default=1, ge=1, le=rooms.MAX_ROUNDS)


@router.post("/rooms/{group_id}/run")
def run_room(group_id: str, body: RunIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)):
    """Starts in the background: poll GET /rooms/{group_id} while status is "running"."""
    return rooms.view(db, rooms.run_rounds(db, group_id, p.user_id, body.rounds), p.user_id)


@router.get("/rooms/{group_id}")
def get_room(group_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return rooms.view(db, rooms.get_room(db, group_id, p.user_id), p.user_id)
