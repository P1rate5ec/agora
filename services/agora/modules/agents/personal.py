"""Personal agents: catch-up briefs, drafts, people suggestions, the approvals queue. Pre-screening: prescreens.py."""
from __future__ import annotations

import json
import logging
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups as core_groups
from agora.core.errors import BadRequest, Forbidden, NotFound
from agora.core.models import User
from agora.core.notify import notify

from . import identity
from . import runtime as rt
from . import skills as installed_skills
from .consent import read_chat, timestamp
from .failures import AIUnavailable
from .models import Agent, Approval, Brief
from .prompting import chat_lines, safe_output

APPROVAL_ACTIONS = ("post", "intro_note", "connect_request", "accept_request")

log = logging.getLogger("agora.agents")


def _blocked(db: Session, a: str, b: str) -> bool:
    from agora.modules.moderation import api as moderation_api

    return bool(moderation_api.is_blocked(db, a, b))


def require_reachable(db: Session, a: str, b: str) -> None:
    from agora.modules.moderation import api as moderation_api

    if _blocked(db, a, b) or not moderation_api.may_reach(db, a, b):
        raise Forbidden("this person is not available")


def get_personal(db: Session, owner_id: str) -> Agent | None:
    return db.execute(select(Agent).where(Agent.owner_user_id == owner_id, Agent.kind == "personal", Agent.enabled.is_(True))
                      .order_by(Agent.created_at).limit(1)).scalar_one_or_none()


def require_personal(db: Session, owner_id: str) -> Agent:
    owner = db.get(User, owner_id)
    if owner is None or owner.status != "active":
        raise Forbidden("this account is not active")
    if not rt.has_opted_in(db, owner_id):
        raise Forbidden("turn on AI features in your agent settings first")
    agent = get_personal(db, owner_id)
    if agent is None:
        raise NotFound("you have no personal agent yet")
    return agent


def create_personal(db: Session, owner_id: str, name: str | None = None) -> Agent:
    if not rt.has_opted_in(db, owner_id):
        raise Forbidden("turn on AI features in your agent settings first")
    existing = get_personal(db, owner_id)
    if existing:
        return existing
    owner = db.get(User, owner_id)
    if name:
        screen_name(name)
    return rt.create_agent(db, "personal", name or f"{(owner.display_name if owner else '') or 'My'} agent".strip(),
                           owner_user_id=owner_id)


def screen_name(name: str) -> None:
    from agora.modules.moderation import api as moderation_api

    if not name.strip():
        raise BadRequest("give your agent a name")
    if not moderation_api.check_text(name)[0]:
        raise BadRequest("this name is not allowed")


def rename(db: Session, owner_id: str, name: str) -> Agent:
    """The name Agora shows. The chat account keeps the name it was made with; every message carries the new one."""
    agent = require_personal(db, owner_id)
    screen_name(name)
    agent.name = " ".join(name.split())[:80]
    user = db.get(User, agent.user_id)
    if user is not None:
        user.display_name = f"{agent.name} (AI)"
    rt.audit(db, agent, "agent.renamed", actor_id=owner_id)
    return agent


def remove(db: Session, owner_id: str) -> None:
    """Delete my personal agent: it leaves its rooms, its waiting drafts are cancelled, its chat account is closed."""
    from . import approvals, rooms

    agent = get_personal(db, owner_id)
    if agent is None:
        raise NotFound("you have no personal agent yet")
    rooms.leave_all(db, owner_id)
    approvals.cancel_pending(db, owner_id, [agent.id])
    identity.retire(db, agent)
    rt.audit(db, agent, "agent.removed", actor_id=owner_id)


def _ask(db: Session, agent: Agent, purpose: str, task: str, blocks: list[tuple[str, str]], max_tokens: int = 1200,
         payer_id: str | None = None, count_rate: bool = True) -> str:
    """One model call for a personal agent. `payer_id`: who pays and whose settings apply (default: the owner)."""
    payer = payer_id or agent.owner_user_id
    tier = rt.tier_for(db, payer, f"personal.{purpose}", "standard")
    extra = "You are a personal research agent working for one person (your owner). Only use what you are given."
    messages = rt.build_messages(task, blocks, skills=installed_skills.for_agent(db, agent))
    text = rt.call_llm(db, purpose=f"personal.{purpose}", system=rt.system_prompt(extra), messages=messages, tier=tier,
                       owner_id=payer, agent=agent, actor_id=payer, max_tokens=max_tokens, count_rate=count_rate)
    return safe_output(text, messages[0]["content"])


PERIODS = {"daily": (24 * 3600, 60), "weekly": (7 * 24 * 3600, 120)}  # seconds back, messages per group


def brief(db: Session, owner_id: str, period: str = "weekly") -> Brief | None:
    """Write and keep a catch-up brief. None: nothing new that AI may read."""
    agent = require_personal(db, owner_id)
    owner = db.get(User, owner_id)
    seconds, limit = PERIODS[period]
    since = time.time() - seconds
    blocks: list[tuple[str, str]] = []
    group_ids: list[str] = []
    failed: AIUnavailable | None = None
    for g in core_groups.groups_of(db, owner_id):
        try:
            msgs = read_chat(db, g, limit=limit)  # audit N9: consented, forward only
        except AIUnavailable as exc:  # one unreadable group must not cost the member the others
            failed = exc
            continue
        rows = [(f"[{m.get('topic') or 'general'}] {m.get('sender_name') or 'member'}", str(m.get("content") or ""))
                for m in msgs if (timestamp(m) or 0) >= since]
        if rows:
            blocks.append((f"messages in group '{g.name}'", chat_lines(rows)))
            group_ids.append(g.id)
    if not blocks:
        if failed is not None:
            raise failed
        return None
    blocks.insert(0, ("the owner's name", owner.display_name if owner else ""))
    text = _ask(db, agent, "brief", f"Write a {period} catch-up brief for the owner: per group, what was discussed, "
                "decisions, questions addressed to them, and papers mentioned.", blocks, 1500)
    row = Brief(owner_id=owner_id, period=period, group_ids=group_ids, text=text)
    db.add(row)
    db.flush()
    rt.audit(db, agent, "personal.brief", actor_id=owner_id, detail={"groups": len(group_ids), "period": period})
    notify(db, owner_id, "agents.brief", f"Your {period} brief is ready", "", {"brief_id": row.id})
    return row


def my_brief(db: Session, owner_id: str, brief_id: str) -> Brief:
    row = db.get(Brief, brief_id)
    if row is None or row.owner_id != owner_id:
        raise NotFound("this brief no longer exists")
    return row


def draft_groups(db: Session, owner_id: str) -> list[dict]:
    """Groups a post draft is allowed in: mine, open, and not humans-only."""
    rows = [{"id": g.id, "name": g.name} for g in core_groups.groups_of(db, owner_id)
            if g.status == "open" and g.ai_policy != "humans_only"]
    return sorted(rows, key=lambda r: r["name"].lower())


def recipient_profile(db: Session, owner_id: str, target_id: str) -> dict:
    """What an intro draft may know about the recipient (audit N9): nothing beyond the name unless the recipient turned
    AI on, and then only fields that are both AI-shareable and visible to the owner (profile.api.visible_profile)."""
    target = db.get(User, target_id)
    out: dict = {"display_name": target.display_name if target else ""}
    if target is None or not rt.has_opted_in(db, target_id):
        return out
    try:
        from agora.modules.profile import api as profile_api

        seen = profile_api.visible_profile(db, target_id, owner_id) or {}
    except Exception:  # noqa: BLE001 - profile module missing: share nothing more
        return out
    shareable = rt.shareable_profile(db, target_id)
    out.update({k: v for k, v in shareable.items() if k in seen and k not in ("user_id", "display_name")})
    return out


def _create_approval(db: Session, agent: Agent, action: str, payload: dict) -> Approval:
    appr = Approval(owner_id=agent.owner_user_id or "", agent_id=agent.id, action=action, payload=payload, status="pending")
    db.add(appr)
    db.flush()
    rt.audit(db, agent, "approval.created", detail={"action": action, "approval_id": appr.id})
    notify(db, appr.owner_id, "agents.approval", "Your AI agent drafted something for you to review", "", {"approval_id": appr.id})
    return appr


def draft(db: Session, owner_id: str, kind: str, instructions: str, group_id: str | None = None,
          target_user_id: str | None = None, topic: str | None = None) -> Approval:
    agent = require_personal(db, owner_id)
    if kind not in ("post", "intro_note"):
        raise BadRequest("kind must be post or intro_note")
    blocks: list[tuple[str, str]] = [("owner's shareable profile", json.dumps(rt.shareable_profile(db, owner_id))),
                                     ("owner's instructions", instructions)]
    if kind == "post":
        if not group_id:
            raise BadRequest("choose a group for the post")
        core_groups.require_member(db, group_id, owner_id)
        group = core_groups.get_group(db, group_id)
        if group.status != "open":
            raise Forbidden("this group is archived")
        if group.ai_policy == "humans_only":
            raise Forbidden("this group is humans-only, so AI cannot draft posts for it")
        blocks.append(("the group's name and description", f"{group.name}\n{group.description or ''}"))
        task = "Draft a short chat post for the owner to review and send themselves. Write only the post."
    else:
        if not target_user_id:
            raise BadRequest("choose a person for the note")
        require_reachable(db, owner_id, target_user_id)
        if target_user_id == owner_id:
            raise BadRequest("choose somebody else for the note")
        blocks.append(("recipient's shareable profile", json.dumps(recipient_profile(db, owner_id, target_user_id))))
        task = "Draft a short, friendly intro note (at most 80 words) from the owner to the recipient, for the owner to review. Write only the note."
    text = _ask(db, agent, f"draft_{kind}", task, blocks)
    return _create_approval(db, agent, kind, {"text": text, "group_id": group_id, "topic": topic or "general",
                                              "target_user_id": target_user_id})


def propose_action(db: Session, owner_id: str, action: str, payload: dict) -> Approval:
    """Agents propose connect requests / accepts in the owner's name; a human must approve."""
    agent = require_personal(db, owner_id)
    if action not in APPROVAL_ACTIONS:
        raise BadRequest("unknown action")
    return _create_approval(db, agent, action, payload)


def decide(db: Session, owner_id: str, approval_id: str, approve: bool, edited_text: str | None = None) -> Approval:
    """Approve (bind + execute exactly once, see `approvals.py`) or reject a pending approval."""
    from . import approvals

    if not approve:
        appr = approvals.reject(db, owner_id, approval_id)
    else:
        appr = approvals.approve(db, owner_id, approval_id, edited_text)
    agent = db.get(Agent, appr.agent_id) if appr.agent_id else None
    rt.audit(db, agent, f"approval.{appr.status}", actor_id=owner_id, owner_id=owner_id,
             detail={"action": appr.action, "approval_id": appr.id})
    if approve:
        approvals.execute(db, owner_id, approval_id)
        rt.audit(db, agent, "approval.executed", actor_id=owner_id, owner_id=owner_id,
                 detail={"action": appr.action, "approval_id": appr.id})
    return appr


def suggest_people(db: Session, owner_id: str, limit: int = 5) -> list[dict]:
    """[{user_id, name, why, score}]: people whose work fits the owner's AI-shareable profile. No model call."""
    from agora.modules.moderation import api as moderation_api
    from agora.modules.profile import api as profile_api

    agent = require_personal(db, owner_id)
    prof = rt.shareable_profile(db, owner_id)
    words = [" ".join(map(str, v)) if isinstance(v, list | tuple) else str(v) for k, v in prof.items() if k != "display_name" and v]
    if not words:
        raise BadRequest("Your AI agent may not use any of your profile yet. Choose what it may use on your profile page.")
    try:
        from agora.modules.matching import api as matching_api

        hits = matching_api.search_people(db, " ".join(words), exclude_user_ids=(owner_id,), limit=limit * 2, viewer_id=owner_id,
                                          basis="matching")  # own-profile query; why names only what owner sees
    except Exception as exc:
        log.warning("people suggestions are not available (%s)", type(exc).__name__)
        raise AIUnavailable("error", retryable=True) from exc
    muted = moderation_api.muted_ids(db, owner_id)
    names = profile_api.visible_names(db, [h["user_id"] for h in hits if h["user_id"] not in muted], owner_id)
    out = [{"user_id": h["user_id"], "name": names[h["user_id"]], "why": h.get("why") or "", "score": h.get("score")}
           for h in hits if h["user_id"] in names and not _blocked(db, owner_id, h["user_id"])][:limit]
    rt.audit(db, agent, "personal.suggest_people", actor_id=owner_id, detail={"count": len(out)})
    return out
