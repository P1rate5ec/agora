"""Display names as this viewer may see them."""
from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.models import User

DELETED = "(deleted account)"
HIDDEN = "A member"


def names(db: Session, viewer_id: str, ids: Iterable[str | None]) -> dict[str, str]:
    """{user_id: name}. Blocked (either way) and unreachable people show as "A member"; one batch of queries."""
    from agora.modules.moderation import api as moderation_api

    wanted = {i for i in ids if i}
    if not wanted:
        return {}
    users = {u.id: u for u in db.execute(select(User).where(User.id.in_(wanted))).scalars()}
    hidden = moderation_api.blocked_ids(db, viewer_id)
    shown = moderation_api.reachable_ids(db, wanted) | {viewer_id}
    out = {}
    for i in wanted:
        u = users.get(i)
        if u is None or u.status == "deleted":
            out[i] = DELETED
        elif i in hidden or i not in shown:
            out[i] = HIDDEN
        else:
            out[i] = u.display_name or HIDDEN
    return out
