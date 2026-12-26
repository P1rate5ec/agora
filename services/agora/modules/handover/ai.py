"""The one place handover text may reach a model: only with the person's consent, never for a group that keeps AI out."""
from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from agora.core import groups as core_groups
from agora.core.models import Group

log = logging.getLogger("agora.handover")

OFF = "AI help is not available right now."
NOT_OPTED_IN = "AI help is off in your settings."
GROUP_NO_AI = "This group keeps AI out, so your answers are not sent to any AI."


def blocker(db: Session, group_id: str, user_id: str) -> str | None:
    """Why AI may not be used for this handover (a sentence for the person), or None when it may."""
    group = db.get(Group, group_id)
    if group is None or group.ai_policy == "humans_only":
        return GROUP_NO_AI
    try:
        from agora.modules.agents import api as agents

        return None if agents.ai_opted_in(db, user_id) else NOT_OPTED_IN
    except Exception:  # noqa: BLE001 - agents switched off or unavailable
        return OFF


def ask(db: Session, group_id: str, user_id: str, purpose: str, system: str, parts: list[tuple[str, str]],
        max_tokens: int) -> str | None:
    """The model's answer, or None (not allowed, switched off, over budget, refused or failed). `parts` is member text
    and goes into the message only. The caller checks the per-handover consent first."""
    if blocker(db, group_id, user_id) is not None:
        return None
    try:
        from agora.modules.agents import api as agents

        content = "\n\n".join(agents.wrap_untrusted(label, value) for label, value in parts)
        text = agents.ask_llm(db, user_id, purpose, system, [{"role": "user", "content": content}],
                              group_id=group_id if core_groups.is_member(db, group_id, user_id) else None,
                              max_tokens=max_tokens, confidential=True)
    except Exception as exc:  # noqa: BLE001 - every caller has a path without AI
        log.info("handover AI call failed (%s)", type(exc).__name__)
        return None
    return (text or "").strip() or None
