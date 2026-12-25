"""Who may be suggested: the one rule for every place that puts a post in front of someone who does not follow its
author (classic For you, later For you pages, suggested discussions). The personal ranker applies the same rule in
`foryou/pipeline._admit`. Followers and the author are never affected."""
from __future__ import annotations

import logging
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.bridge import get_social_bridge
from agora.core.models import User

from . import service
from .foryou import prefs

log = logging.getLogger(__name__)


def unsuggestable(db: Session, viewer: User, account_ids: Iterable[str],
                  followed: Iterable[str] = ()) -> set[str]:
    """Accounts (of `account_ids`) whose posts must not be suggested to `viewer`: the author switched suggestions off
    or is a younger member (or the viewer is one and the pair rule says no), and the viewer does not follow them.
    `followed`: accounts already known to be followed. If follows cannot be read, only those count."""
    wanted = {a for a in account_ids if a} - {viewer.mastodon_account_id} - set(followed)
    if not wanted:
        return set()
    users = db.execute(select(User).where(User.mastodon_account_id.in_(wanted))).scalars().all()
    opted_out = prefs.not_recommendable(db, {u.id for u in users})
    young_viewer = prefs.is_minor(db, viewer.id)
    hidden = {u.mastodon_account_id for u in users
              if u.id in opted_out or prefs.is_minor(db, u.id)
              or (young_viewer and not service._teen_ok(db, viewer.id, u.id))}
    if not hidden or not viewer.mastodon_account_id:
        return hidden
    try:
        return hidden - {str(a) for a in get_social_bridge().following(viewer.mastodon_account_id)}
    except Exception:  # fail closed: without the follow list nobody else counts as followed
        log.warning("suggest follow lookup failed", exc_info=True)
        return hidden
