"""Agent runtime: settings, budgets and prices, audit, memory, and `call_llm`. Prompts: prompting.py. Chat accounts:
identity.py. Rate limit: ratelimit.py."""
from __future__ import annotations

import hashlib
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.models import User

from . import spendcap
from .identity import agent_user, create_agent
from .models import Agent, AgentMemory, AgentSettings, AuditLog, Budget, Usage
from .prompting import STANDING_RULES, build_messages, system_prompt, untrusted

__all__ = ["STANDING_RULES", "agent_user", "build_messages", "create_agent", "system_prompt", "untrusted"]

AI_LABEL = "[AI]"
TIERS = ("fast", "standard", "deep")
DEFAULT_BUDGETS = {
    "owner": {"daily_tokens": 60_000, "monthly_tokens": 1_000_000, "daily_usd": 0.50, "monthly_usd": 10.0},
    "group": {"daily_tokens": 120_000, "monthly_tokens": 2_000_000, "daily_usd": 1.00, "monthly_usd": 20.0},
    # one member's questions to one group's assistant, so nobody can use up the whole group's day alone
    "asker": {"daily_tokens": 40_000, "monthly_tokens": 600_000, "daily_usd": 0.35, "monthly_usd": 6.0},
    # calls no person or group pays for (paper summaries without a user, system jobs); scope_id is "system"
    "system": {"daily_tokens": 2_000_000, "monthly_tokens": 30_000_000, "daily_usd": 2.0, "monthly_usd": 20.0},
    # "global" (spendcap.py) lies over all of these: the most Agora spends on AI in a day and a month
}
# USD per 1M tokens (input, output), from the provider's public price list (checked 2026-12-25). A model that is not
# listed is charged at the "standard" price.
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-6": (2.0, 10.0), "claude-opus-5-6": (4.0, 20.0),
          "claude-sonnet-5-5": (2.0, 10.0), "claude-opus-5-5": (4.0, 20.0), "fake": (0.0, 0.0)}
LONG_PROMPT_TOKENS = 100_000  # above this prompt size some models cost more
LONG_PROMPT_PRICES = {"claude-haiku-5-5": (0.50, 2.50)}
TIER_MODEL = {"fast": "claude-haiku-5-5", "standard": "claude-sonnet-5-6", "deep": "claude-opus-5-6"}
TIER_PRICE = {tier: PRICES[model] for tier, model in TIER_MODEL.items()}
RATE_LIMIT_PER_MINUTE = 6  # LLM calls per agent (or per owner when no agent) per minute
RATE_LIMIT_PER_HOUR = 60
RECENT_TURNS = 10

_BUDGET_TEXT = {"owner": "You have used your AI allowance for {when}.", "group": "This group has used its AI allowance for {when}.",
                "asker": "You have used your share of this group's AI allowance for {when}.",
                "system": "Agora's own AI allowance for {when} is used up.", "global": "Agora has used all of its AI for {when}."}


class BudgetExceeded(HTTPException):
    """429. `scope` and `period` ("daily" | "monthly") say which limit; `detail` is a sentence for the member."""

    reason = "budget"

    def __init__(self, period: str, scope: str = "owner"):
        self.period, self.scope = period, scope
        when = "this month" if period == "monthly" else "today"
        again = "It starts again on the 1st." if period == "monthly" else "It starts again at midnight UTC."
        super().__init__(status_code=429, detail=f"{_BUDGET_TEXT.get(scope, _BUDGET_TEXT['owner']).format(when=when)} {again}")


class RateLimited(HTTPException):
    reason = "rate_limit"

    def __init__(self, why: str = "That was a lot of AI requests in a short time. Please try again in a minute."):
        super().__init__(status_code=429, detail=why)


# ---------- settings ----------

def get_settings_row(db: Session, user_id: str) -> AgentSettings:
    row = settings_or_none(db, user_id)
    if row is None:
        row = AgentSettings(user_id=user_id, ai_opt_in=False, shareable_fields=[], tiers={})
        db.add(row)
        db.flush()
    return row


def settings_or_none(db: Session, user_id: str) -> AgentSettings | None:
    """Read without creating the row (a look at someone else's settings must not write)."""
    return db.execute(select(AgentSettings).where(AgentSettings.user_id == user_id)).scalar_one_or_none()


def has_opted_in(db: Session, user_id: str) -> bool:
    row = settings_or_none(db, user_id)
    return bool(row and row.ai_opt_in)


def tier_for(db: Session, user_id: str | None, feature: str, default: str = "standard") -> str:
    if user_id:
        row = settings_or_none(db, user_id)
        if row and (row.tiers or {}).get(feature) in TIERS:
            return row.tiers[feature]
    return default


def shareable_profile(db: Session, user_id: str) -> dict:
    """Only profile fields the person marked agent-shareable.

    Source of truth is `profile.api.agent_profile` (the profile module's per-field `agent_shareable` flag). If that
    is unavailable, fall back to `get_profile` filtered by this module's `shareable_fields` setting.
    """
    user = db.get(User, user_id)
    out: dict = {"display_name": user.display_name if user else ""}
    try:
        from agora.modules.profile import api as profile_api
    except Exception:  # noqa: BLE001 - profile module may not exist yet
        return out
    agent_view = getattr(profile_api, "agent_profile", None)
    if agent_view is not None:
        try:
            prof = agent_view(db, user_id) or {}
        except Exception:  # noqa: BLE001
            prof = {}
        out.update({k: v for k, v in prof.items() if k != "user_id"})
        return out
    own = settings_or_none(db, user_id)
    allowed = set((own.shareable_fields if own else None) or [])
    try:
        prof = profile_api.get_profile(db, user_id) or {}
    except Exception:  # noqa: BLE001
        prof = {}
    out.update({k: prof[k] for k in allowed if k in prof and k != "user_id"})
    return out


# ---------- agents as users ----------

def labelled(agent: Agent, text: str) -> str:
    """Every message an agent posts carries the AI label."""
    return f"{AI_LABEL} **{agent.name}** (AI agent): {text}"


# ---------- audit ----------

def audit(db: Session, agent: Agent | None, action: str, actor_id: str | None = None, group_id: str | None = None,
          detail: dict | None = None, owner_id: str | None = None) -> None:
    db.add(AuditLog(agent_id=agent.id if agent else None, owner_id=agent.owner_user_id if agent else owner_id,
                    actor_id=actor_id, action=action, group_id=group_id, detail=detail or {}))
    db.flush()


# ---------- memory ----------

def memory_scope(group_id: str, topic: str | None, user_id: str | None, private: bool) -> str:
    """Whose conversation a memory row belongs to. It always ends with the asker's id (erasure looks for that), and what
    a member asked in private is kept apart from what they asked in front of the group."""
    t = hashlib.sha256(topic.encode()).hexdigest()[:16] if topic else "*"
    return f"group:{group_id}:{t}:{'private' if private else 'open'}:{user_id or 'group'}"


def peek_memory(db: Session, agent_id: str, scope: str) -> AgentMemory | None:
    """The memory row if there is one. Reading writes nothing, so the connection can be released for the model call."""
    return db.execute(select(AgentMemory).where(AgentMemory.agent_id == agent_id, AgentMemory.scope == scope)
                      .order_by(AgentMemory.created_at).limit(1)).scalar_one_or_none()


def forget_member(db: Session, user_id: str) -> int:
    """Delete everything assistants remember of one member's own conversations."""
    from sqlalchemy import delete

    return db.execute(delete(AgentMemory).where(AgentMemory.scope.endswith(f":{user_id}", autoescape=True))
                      .execution_options(synchronize_session=False)).rowcount or 0


def get_memory(db: Session, agent_id: str, scope: str) -> AgentMemory:
    mem = peek_memory(db, agent_id, scope)
    if mem is None:
        mem = AgentMemory(agent_id=agent_id, scope=scope, summary="", recent=[], agent_chain=0)
        db.add(mem)
        db.flush()
    return mem


def remember(db: Session, mem: AgentMemory, role: str, content: str) -> None:
    """Append a turn; when recent turns overflow, fold the oldest into the rolling summary (no LLM call)."""
    recent = list(mem.recent or []) + [{"role": role, "content": content[:2000]}]
    if len(recent) > RECENT_TURNS:
        old, recent = recent[:-RECENT_TURNS], recent[-RECENT_TURNS:]
        folded = " | ".join(f"{t['role']}: {t['content'][:200]}" for t in old)
        mem.summary = (mem.summary + " | " + folded)[-4000:] if mem.summary else folded[-4000:]
    mem.recent = recent
    db.flush()


# ---------- budgets, rate limits, LLM gateway ----------

def _now() -> datetime:
    return datetime.now(UTC)


def default_budget(scope_type: str) -> dict:
    return spendcap.defaults() if scope_type == spendcap.SCOPE[0] else dict(DEFAULT_BUDGETS[scope_type])


def budget_for(db: Session, scope_type: str, scope_id: str) -> dict:
    row = db.execute(select(Budget).where(Budget.scope_type == scope_type, Budget.scope_id == scope_id)).scalar_one_or_none()
    if row is None:
        return default_budget(scope_type)
    return {"daily_tokens": row.daily_tokens, "monthly_tokens": row.monthly_tokens, "daily_usd": row.daily_usd,
            "monthly_usd": row.monthly_usd}


def set_budget(db: Session, scope_type: str, scope_id: str, **limits: float) -> dict:
    row = db.execute(select(Budget).where(Budget.scope_type == scope_type, Budget.scope_id == scope_id)).scalar_one_or_none()
    if row is None:
        row = Budget(scope_type=scope_type, scope_id=scope_id, **default_budget(scope_type))
        db.add(row)
    for k, v in limits.items():
        if v is not None and k in ("daily_tokens", "monthly_tokens", "daily_usd", "monthly_usd"):
            setattr(row, k, v)
    db.flush()
    if scope_type == spendcap.SCOPE[0]:
        spendcap.rearm(db)
    return budget_for(db, scope_type, scope_id)


def usage_totals(db: Session, scope_type: str, scope_id: str) -> dict:
    if scope_type == "asker":  # never set by staff and not a column of Usage: its counters start at zero
        return {"day": {"tokens": 0, "usd": 0.0}, "month": {"tokens": 0, "usd": 0.0}}
    if scope_type == spendcap.SCOPE[0]:
        conds = []
    elif scope_type == "system":
        conds = [Usage.owner_id.is_(None), Usage.group_id.is_(None)]
    else:
        conds = [(Usage.owner_id if scope_type == "owner" else Usage.group_id) == scope_id]
    now = _now()
    day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month0 = day0.replace(day=1)
    out: dict = {}
    for name, since in (("day", day0), ("month", month0)):
        tok, usd = db.execute(select(func.coalesce(func.sum(Usage.input_tokens + Usage.output_tokens), 0),
                                     func.coalesce(func.sum(Usage.cost_usd), 0.0))
                              .where(*conds, Usage.created_at >= since)).one()
        out[name] = {"tokens": int(tok), "usd": round(float(usd), 6)}
    return out


def price_key(model: str) -> str | None:
    """The PRICES entry for a model id, also for a dated id ("<model>-20261001")."""
    if model in PRICES:
        return model
    return next((k for k in sorted(PRICES, key=len, reverse=True) if model.startswith(k + "-")), None)


def estimate_cost(model_or_tier: str, input_tokens: int, output_tokens: int) -> float:
    key = price_key(TIER_MODEL.get(model_or_tier, model_or_tier)) or TIER_MODEL["standard"]
    pin, pout = PRICES[key]
    if input_tokens > LONG_PROMPT_TOKENS:
        pin, pout = LONG_PROMPT_PRICES.get(key, (pin, pout))
    return (input_tokens * pin + output_tokens * pout) / 1_000_000


def call_llm(db: Session | None, *, purpose: str, system: str, messages: list[dict[str, str]], tier: str = "standard",
             owner_id: str | None = None, group_id: str | None = None, agent: Agent | None = None,
             actor_id: str | None = None, max_tokens: int = 1024, confidential: bool = False, count_rate: bool = True,
             asker_group: bool = False) -> str:
    """The one budget-checked, rate-limited, audited path to the model (see `gateway.complete`)."""
    from .gateway import complete

    return complete(db, purpose=purpose, system=system, messages=messages, tier=tier, owner_id=owner_id,
                    group_id=group_id, agent=agent, actor_id=actor_id, max_tokens=max_tokens, confidential=confidential,
                    count_rate=count_rate, asker_group=asker_group)
