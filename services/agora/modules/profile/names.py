"""Many members' names (and a few profile fields) as one viewer may see them, in a fixed number of queries (lists:
notifications, feeds, questions, search).

Same answer as `service.visible(...)` for each id, restricted to the fields asked for: nothing for someone the viewer
may not see (a block either way, or an account that may not be reached at all); else each field when its visibility
lets the viewer see it, and the display name falling back to the account name (which requests, groups and matching
already show)."""
from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.models import User

from .models import Profile
from .service import CONTENT_FIELDS, DEFAULT_VISIBILITY, LEVELS, MINOR_DEFAULT_VISIBILITY, taxonomy

log = logging.getLogger("agora.profile")


def _minor(owner: User) -> bool:
    # Shown accounts passed the age check for the current minimum; a 13-17 one is checked but not adult-confirmed.
    return (not owner.is_agent) and not owner.adult_confirmed and owner.age_checked


def _level(row: Profile, owner: User, field: str) -> str:
    minor = _minor(owner)
    lvl = (row.visibility or {}).get(field) or (MINOR_DEFAULT_VISIBILITY if minor else DEFAULT_VISIBILITY).get(field, "private")
    return lvl if lvl in LEVELS else "private"


def _shown(db: Session, ids: set[str], viewer_id: str) -> set[str]:
    from agora.modules.moderation import api as mod

    return set(mod.reachable_ids(db, ids)) - set(mod.blocked_ids(db, viewer_id))


def visible_cards(db: Session, user_ids: Iterable[str], viewer_id: str,
                  fields: tuple[str, ...] = ()) -> dict[str, dict[str, Any]]:
    """{user_id: {"user_id", "display_name", <each of `fields` the viewer may see>}} for the ids the viewer may see;
    the others are left out. Fails closed (an empty answer). The viewer's own card is the full one."""
    fields = tuple(f for f in fields if f in CONTENT_FIELDS and f != "display_name")
    ids = {u for u in user_ids if u}
    if not ids:
        return {}
    others = ids - {viewer_id}
    try:
        shown = (_shown(db, others, viewer_id) if others else set()) | (ids & {viewer_id})
    except Exception:  # noqa: BLE001 - uncertain = nobody shown
        log.warning("safety_check_failed check=visible_cards")
        return {}
    if not shown:
        return {}
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(shown)))}
    rows = {r.user_id: r for r in db.scalars(select(Profile).where(Profile.user_id.in_(shown)))}
    wanted = ("display_name", *fields)
    needs = {uid for uid, r in rows.items() if uid in users and uid != viewer_id
             and any(_level(r, users[uid], f) in ("followers", "matches") for f in wanted)}
    connected: set[str] = set()
    follows: set[str] = set()
    if needs:
        try:
            from agora.modules.requests import api as req

            if hasattr(req, "connections_of"):  # one query for the viewer's connections
                connected = set(req.connections_of(db, viewer_id)) & needs
            else:  # an older requests api: per member (only those whose fields need it)
                connected = {uid for uid in needs if req.are_connected(db, uid, viewer_id)}
        except Exception:  # noqa: BLE001 - not connected as far as we know
            log.debug("requests module unavailable")
        ask = sorted(uid for uid in needs - connected
                     if any(_level(rows[uid], users[uid], f) == "followers" for f in wanted))[:100]
        if ask:
            try:
                from .follows import viewer_follows

                follows = {uid for uid, yes in viewer_follows(db, viewer_id, ask).items() if yes}
            except Exception:  # noqa: BLE001 - not following as far as we know
                log.debug("feed engine unavailable")
    out: dict[str, dict[str, Any]] = {}
    for uid in shown:
        u = users.get(uid)
        if u is None:
            continue
        card: dict[str, Any] = {"user_id": uid, "display_name": u.display_name}
        r = rows.get(uid)
        if r is not None:
            for f in wanted:
                lvl = "public" if uid == viewer_id else _level(r, u, f)
                ok = lvl == "public" or (lvl == "followers" and uid in connected | follows) or (
                    lvl == "matches" and uid in connected)
                if ok and (f != "display_name" or r.display_name):
                    card[f] = getattr(r, f)
        out[uid] = card
    return out


def visible_names(db: Session, user_ids: Iterable[str], viewer_id: str) -> dict[str, str]:
    """{user_id: name} for the ids (other than the viewer) the viewer may see; the others are left out."""
    ids = {u for u in user_ids if u and u != viewer_id}
    return {uid: c["display_name"] for uid, c in visible_cards(db, ids, viewer_id).items()}


def listed_for_matches(db: Session, user_ids: Iterable[str], fields: tuple[str, ...]) -> dict[str, dict[str, Any]]:
    """profile.api.listed_for_matches."""
    standard = {f: {str(x).lower() for x in taxonomy().get(f, [])} for f in fields}
    rows = db.execute(select(Profile, User).join(User, User.id == Profile.user_id).where(Profile.user_id.in_(set(user_ids))))
    return {row.user_id: {f: [x for x in (getattr(row, f) or []) if " ".join(str(x).lower().split()) in standard[f]]
                          for f in fields if _level(row, owner, f) in ("public", "matches")}
            for row, owner in rows if owner.status == "active" and owner.adult_confirmed}
