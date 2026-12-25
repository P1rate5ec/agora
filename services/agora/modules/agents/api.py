"""Functions other modules may call. Import lazily: `from agora.modules.agents import api as agents_api`."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from . import assistant, lifecycle
from . import runtime as rt


def ai_visible_messages(db: Session, group, msgs: list[dict]) -> list[dict]:
    """The chat messages AI may see in `group` (audit N9): posted after the group allowed AI, by senders who agreed.
    Every AI reader of group chat (built-in or connected outside AI) must pass messages through this."""
    from .consent import ai_visible

    return ai_visible(db, group, msgs)


def group_assistant_summarize(db: Session, group_id: str, topic: str | None = None) -> str:
    """Summary of a group's chat (optionally one topic) by its assistant. Raises 404 if the assistant is off."""
    return assistant.summarize(db, group_id, topic)


def ask_llm(db: Session | None, owner_id: str | None, purpose: str, system: str, messages: list[dict[str, str]],
            tier: str = "standard", group_id: str | None = None, max_tokens: int = 1024,
            confidential: bool = False, standing_rules: bool = True) -> str:
    """Budget-checked, rate-limited, audited LLM gateway for every module.

    `system` must be your own fixed instructions; put any user/agent/web/paper text in `messages`
    (wrap it with `wrap_untrusted`). The standing safety rules are prepended to `system` for you.
    With neither `owner_id` nor `group_id` the call is charged to the system budget. `confidential=True` marks
    sealed or unpublished member material: refused unless the provider is confirmed zero-retention.
    Raises HTTP 429 when a budget or rate limit is exhausted, 503 when the operator paused agents, and
    `failures.AIUnavailable` (503, or 422 when the model declined) when the provider gave no usable answer: it is an
    HTTPException whose `detail` is a plain sentence, so a route may simply let it through.
    `max_tokens` is the length of the answer; room for the model's own thinking is added by the gateway.
    `db=None` is only for callers handed no session (see `gateway.complete`). `standing_rules=False` skips the
    agent rules (for plain model answers that are not an agent speaking, e.g. Field Verdict benchmark answers).
    """
    return rt.call_llm(db, purpose=purpose, system=rt.system_prompt(system) if standing_rules else system, messages=messages, tier=tier,
                       owner_id=owner_id, group_id=group_id, actor_id=owner_id, max_tokens=max_tokens,
                       confidential=confidential)


def wrap_untrusted(label: str, text: str) -> str:
    """Wrap untrusted text for a `messages` entry."""
    return rt.untrusted(label, text)


def ai_opted_in(db: Session, user_id: str) -> bool:
    """True when the user turned on AI features for their private content (off by default)."""
    return rt.has_opted_in(db, user_id)


def export_user_data(db: Session, user_id: str) -> dict:
    return lifecycle.export_user_data(db, user_id)


def audit_summary(db: Session, group_id: str) -> list[dict]:
    """What AI agents did in a group (metadata only): [{agent_id, agent_name, actions, count, first_at, last_at}]."""
    return lifecycle.audit_summary(db, group_id)


def purge_expired(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Retention job; also runs while the module is off."""
    return lifecycle.purge_expired(db, now)


PERIODIC_JOBS = [("agents.purge_expired", purge_expired, 86400)]
