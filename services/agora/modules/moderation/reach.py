"""Who may be reached at all (launch guarantee C: one may-A-reach-B rule).

An account may be reached or shown to other members only while it is a member in good standing: it exists, its
status is "active" (not banned, deactivated, deleted, or "pending" as a new or age-held account) and it passed the
sign-up age check for the current minimum age (core.auth.age_passed). An AI agent is reachable while the human who
owns it is; agents without an owner (group and system agents) are made by Agora itself.

`safety.may_reach` combines this with blocks and the rule for younger members; features call it through
`moderation.api.may_reach` / `moderation.api.is_reachable`."""
from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.auth import age_passed
from agora.core.models import User


def _ok(user: User | None, owner: User | None = None) -> bool:
    if user is None or user.status != "active":
        return False
    if user.is_agent:
        return not user.owner_user_id or _ok(owner)
    return age_passed(user)


def is_reachable(db: Session, user_id: str | None) -> bool:
    user = db.get(User, user_id) if user_id else None
    owner = db.get(User, user.owner_user_id) if user is not None and user.is_agent and user.owner_user_id else None
    return _ok(user, owner)


def reachable_ids(db: Session, user_ids: Iterable[str]) -> set[str]:
    """The reachable subset of `user_ids` (two queries)."""
    ids = {u for u in user_ids if u}
    if not ids:
        return set()
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(ids)))}
    owner_ids = {u.owner_user_id for u in users.values() if u.is_agent and u.owner_user_id}
    owners = {u.id: u for u in db.scalars(select(User).where(User.id.in_(owner_ids)))} if owner_ids else {}
    return {uid for uid, u in users.items() if _ok(u, owners.get(u.owner_user_id or ""))}
