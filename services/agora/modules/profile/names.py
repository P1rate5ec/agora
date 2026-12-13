"""Names of many members as one viewer may see them, in a fixed number of queries (lists: notifications, feeds).

Same answer as `service.visible(...)["display_name"]` for each id: nothing for someone the viewer may not see (a block
either way, or an account that may not be reached at all), else the profile's display name when its visibility lets
the viewer see it, else the account name (which requests, groups and matching already show)."""
from __future__ import annotations

import logging
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.models import User

from .models import Profile
from .service import DEFAULT_VISIBILITY, LEVELS, MINOR_DEFAULT_VISIBILITY

log = logging.getLogger("agora.profile")


def _level(row: Profile, owner: User) -> str:
    # Shown accounts passed the age check for the current minimum; a 13-17 one is checked but not adult-confirmed.
    minor = (not owner.is_agent) and not owner.adult_confirmed and owner.age_checked
    lvl = (row.visibility or {}).get("display_name") or (MINOR_DEFAULT_VISIBILITY if minor else DEFAULT_VISIBILITY)["display_name"]
    return lvl if lvl in LEVELS else "private"


def visible_names(db: Session, user_ids: Iterable[str], viewer_id: str) -> dict[str, str]:
    """{user_id: name} for the ids the viewer may see; the others are left out. Fails closed (an empty answer)."""
    ids = {u for u in user_ids if u and u != viewer_id}
    if not ids:
        return {}
    try:
        from agora.modules.moderation import api as mod

        shown = set(mod.reachable_ids(db, ids)) - set(mod.blocked_ids(db, viewer_id))
    except Exception:  # noqa: BLE001 - uncertain = nobody named
        log.warning("safety_check_failed check=visible_names")
        return {}
    if not shown:
        return {}
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(shown)))}
    rows = {r.user_id: r for r in db.scalars(select(Profile).where(Profile.user_id.in_(shown)))}
    needs = {uid for uid, r in rows.items() if r.display_name and uid in users and _level(r, users[uid]) != "public"}
    connected: set[str] = set()
    follows: set[str] = set()
    if needs:
        try:
            from agora.modules.requests import api as req

            connected = set(req.connections_of(db, viewer_id)) & needs
        except Exception:  # noqa: BLE001 - not connected as far as we know
            log.debug("requests module unavailable")
        ask = sorted(uid for uid in needs - connected if _level(rows[uid], users[uid]) == "followers")[:100]
        if ask:
            try:
                from .follows import viewer_follows

                follows = {uid for uid, yes in viewer_follows(db, viewer_id, ask).items() if yes}
            except Exception:  # noqa: BLE001 - not following as far as we know
                log.debug("feed engine unavailable")
    out: dict[str, str] = {}
    for uid in shown:
        u = users.get(uid)
        if u is None:
            continue
        r = rows.get(uid)
        lvl = _level(r, u) if r is not None and r.display_name else "private"
        ok = lvl == "public" or (lvl == "followers" and uid in connected | follows) or (lvl == "matches" and uid in connected)
        out[uid] = r.display_name if (r is not None and r.display_name and ok) else u.display_name
    return out
