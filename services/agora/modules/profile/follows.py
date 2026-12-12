""""Do I follow X?" for one or many members, on the viewer's own engine token, ONE engine read per request (the same
session cache `service._viewer_following` keeps for profile lists: 2026-12-11 rate-limit fix, never per profile)."""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.models import User

from . import service

log = logging.getLogger(__name__)
MAX_BATCH = 100


def viewer_follows(db: Session, viewer_id: str, user_ids: list[str]) -> dict[str, bool]:
    """{user_id: True when the viewer follows that member on the feed}. False for unknown, removed, blocked (either way)
    and pairs the younger-member rule keeps apart, so the answer never tells whether an account exists. No feed
    account on either side: False, and no engine call."""
    ids = list(dict.fromkeys(str(u) for u in user_ids if u))[:MAX_BATCH]
    out = dict.fromkeys(ids, False)
    viewer = db.get(User, viewer_id)
    if viewer is None or not viewer.mastodon_account_id or not ids:
        return out
    users = {u.id: u for u in db.execute(select(User).where(User.id.in_(ids))).scalars()
             if u.status == "active" and u.mastodon_account_id and u.id != viewer_id}
    if not users:
        return out
    following = service._viewer_following(db, viewer.mastodon_account_id)  # one engine call, cached per request
    for uid, u in users.items():
        if str(u.mastodon_account_id) not in following:
            continue
        out[uid] = not service._blocked(db, uid, viewer_id) and service._teen_pair_ok(db, uid, viewer_id)
    return out
