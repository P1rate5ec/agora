"""AI consent per sender, forward only (audit N9).

A group's AI (the group assistant, members' personal agents, members' connected outside AIs, AI study rooms) sees a
chat message only when BOTH hold:
1. it was posted while the group's ai_policy allowed AI: at or after `ai_since` (the latest switch away from
   humans_only, or the group's creation when it allowed AI from the start). Messages written under the humans-only
   promise stay out, even after an admin switches the policy.
2. its sender agreed: an AI agent, a member who turned AI features on (AgentSettings.ai_opt_in), or a member who
   joined while the group already allowed AI (they joined knowing it). Unknown senders (the bridge bot, deleted
   accounts) are left out.
A message without a usable timestamp is left out (fail closed).

Policy changes are recorded in agents_group_ai_windows and every human member is notified (no message text).
Rollback: drop the filter calls in assistant/personal/rooms/byoagent tools; the table is additive.
Observability: an `ai_context_filtered` log line with kept/dropped counts (group id only, never text).
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.ids import utcnow
from agora.core.models import Group, GroupMember, User
from agora.core.notify import notify

from .models import AgentSettings, GroupAiWindow

log = logging.getLogger("agora.agents")
# Groups that allowed AI from creation: the creator and initial members are added in the same request as the group.
JOIN_SLACK = timedelta(seconds=5)


def _aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=UTC) if dt is not None and dt.tzinfo is None else dt


def window(db: Session, group_id: str) -> GroupAiWindow | None:
    return db.execute(select(GroupAiWindow).where(GroupAiWindow.group_id == group_id)).scalar_one_or_none()


def ai_since(db: Session, group: Group) -> datetime | None:
    """Start of the current AI-allowed period, or None while the group is humans-only."""
    if group.ai_policy == "humans_only":
        return None
    row = window(db, group.id)
    if row is not None and row.ai_since is not None:
        return _aware(row.ai_since)
    if row is not None:  # recorded as humans-only but the group allows AI now (missed event): start now
        row.ai_since, row.policy = utcnow(), group.ai_policy
        db.flush()
        return _aware(row.ai_since)
    return _aware(group.created_at)  # allowed AI from creation (no switch recorded)


def _window_for_update(db: Session, group_id: str) -> GroupAiWindow:
    """The group's window row, created if missing and locked for this transaction. group_id is unique: a concurrent
    first switch that inserted it first wins and this one uses that row (savepoint), so two admins switching at once
    never fail and never leave two rows."""
    if window(db, group_id) is None:
        try:
            with db.begin_nested():
                row = GroupAiWindow(group_id=group_id, policy="humans_only", ai_since=None)
                db.add(row)
                db.flush()
        except IntegrityError:
            pass  # another transaction created it first: use that row
    q = select(GroupAiWindow).where(GroupAiWindow.group_id == group_id).execution_options(populate_existing=True)
    if db.get_bind().dialect.name == "postgresql":
        q = q.with_for_update()
    return db.execute(q).scalar_one()


def record_policy_change(db: Session, group_id: str, policy: str) -> None:
    """`group.ai_policy_changed`: open or close the AI window and tell the members."""
    group = db.get(Group, group_id)
    if group is None:
        return
    row = _window_for_update(db, group_id)
    was_open = row.ai_since is not None
    if policy == "humans_only":
        row.ai_since = None
    elif not was_open:
        row.ai_since = utcnow()  # forward only: nothing written before this moment
    changed = row.policy != policy or (policy != "humans_only" and not was_open)
    row.policy = policy
    db.flush()
    if not changed:
        return
    text = {"humans_only": "AI can no longer read or post in this group.",
            "read": "AI agents may now read NEW messages from members who agreed to AI; earlier messages stay private.",
            "post": "AI agents may now read NEW messages from members who agreed to AI and post AI-labelled replies; "
                    "earlier messages stay private."}.get(policy, "The group's AI setting changed.")
    from agora.core import groups as core_groups

    for uid in core_groups.member_ids(db, group_id, humans_only=True):
        notify(db, uid, "group.ai_policy", "A group changed its AI setting", text, {"group_id": group_id, "ai_policy": policy})


def _members(db: Session, group_id: str) -> dict[str, datetime]:
    rows = db.execute(select(GroupMember.user_id, GroupMember.joined_at).where(GroupMember.group_id == group_id)).all()
    out: dict[str, datetime] = {}
    for uid, joined in rows:
        j = _aware(joined)
        if j is not None and (uid not in out or j > out[uid]):
            out[uid] = j
    return out


def _ts(m: dict[str, Any]) -> float | None:
    ts = m.get("timestamp")
    if isinstance(ts, int | float) and not isinstance(ts, bool):
        return float(ts)
    try:
        return datetime.fromisoformat(str(ts)).timestamp() if ts else None
    except ValueError:
        return None


def ai_visible(db: Session, group: Group, msgs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The subset of `msgs` (chat bridge get_messages shape) that AI may see. See the module docstring."""
    since = ai_since(db, group)
    if since is None or not msgs:
        return []
    zids = {str(m.get("sender_id")) for m in msgs if m.get("sender_id") is not None}
    users = {u.zulip_user_id: u for u in db.execute(select(User).where(User.zulip_user_id.in_(zids))).scalars()} if zids else {}
    humans = [u.id for u in users.values() if not u.is_agent]
    opted = set(db.execute(select(AgentSettings.user_id).where(AgentSettings.user_id.in_(humans),
                                                              AgentSettings.ai_opt_in.is_(True))).scalars()) if humans else set()
    joined = _members(db, group.id)
    slack = JOIN_SLACK if window(db, group.id) is None else timedelta(0)  # no slack after a recorded switch
    out = []
    for m in msgs:
        ts = _ts(m)
        u = users.get(str(m.get("sender_id")))
        if ts is None or ts < since.timestamp() or u is None or u.status == "deleted":
            continue
        if u.is_agent or u.id in opted or (u.id in joined and joined[u.id] >= since - slack):
            out.append(m)
    if len(out) != len(msgs):
        log.info("ai_context_filtered group=%s kept=%d dropped=%d", group.id, len(out), len(msgs) - len(out))
    return out
