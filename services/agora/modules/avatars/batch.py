"""Avatars for a list of members in a fixed number of queries.

`many(db, ids, viewer)` answers the same as `{id: service.public_view(db, id, viewer)}`: every list in the app asks for
its faces in one call, so this must not grow with the list. The picture itself is never read here, only whether there is
one. A younger/adult pair (rare) is still asked one by one."""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.models import User

from . import catalogue, service
from .models import AvatarsAvatar


def _shown_owners(db: Session, ids: list[str], viewer_id: str | None) -> set[str]:
    """`service._visible_owner` for many."""
    active = set(db.scalars(select(User.id).where(User.id.in_(ids), User.status == "active")))
    others = active - {viewer_id}
    if not others:
        return active
    try:
        from agora.modules.moderation import api as mod
    except ImportError:
        return active
    hidden = others - mod.reachable_ids(db, others)
    if viewer_id:
        hidden |= mod.blocked_ids(db, viewer_id)
    return active - (hidden - {viewer_id})


def _photo_shown(db: Session, levels: dict[str, str], viewer_id: str | None) -> set[str]:
    """`service._photo_allowed` for many: `levels` is {owner: photo_visibility} of owners who have a picture."""
    own = {viewer_id} & set(levels) if viewer_id else set()
    asked = {o for o, level in levels.items() if level != "private"} - own
    if not viewer_id or not asked:
        return {o for o in own if o}
    if any(levels[o] != "public" for o in asked):
        try:
            from agora.modules.requests import api as requests_api

            friends = set(requests_api.connections_of(db, viewer_id))
        except Exception:  # noqa: BLE001 - requests missing: nobody counts as connected (fails closed)
            friends = set()
        asked = {o for o in asked if levels[o] == "public" or o in friends}
    try:
        from agora.modules.moderation import api as mod
    except ImportError:
        return {o for o in own if o}  # without the rule for younger members, no picture is shown to others
    minors = mod.minor_ids(db, asked | {viewer_id}) if asked else set()
    mine = viewer_id in minors
    allowed = {o for o in asked if (o in minors) == mine or mod.teen_pair_allowed(db, o, viewer_id)}
    return allowed | {o for o in own if o}


def many(db: Session, owner_ids: Iterable[str], viewer_id: str | None) -> dict[str, dict[str, Any] | None]:
    ids = list(dict.fromkeys(i for i in owner_ids if i))
    if not ids:
        return {}
    shown = _shown_owners(db, ids, viewer_id)
    a = AvatarsAvatar
    rows = {r.user_id: r for r in db.execute(select(
        a.user_id, a.mode, a.spec, a.photo_version, a.photo_visibility,
        (a.photo.is_not(None) & a.photo_removed.is_(False)).label("usable")).where(a.user_id.in_(shown)))}
    levels = {uid: r.photo_visibility if r.photo_visibility in service.PHOTO_LEVELS else service.DEFAULT_PHOTO_VISIBILITY
              for uid, r in rows.items() if r.mode == "photo" and r.usable}
    photo = _photo_shown(db, levels, viewer_id)
    out: dict[str, dict[str, Any] | None] = {}
    for uid in ids:
        if uid not in shown:
            out[uid] = None
            continue
        row = rows.get(uid)
        out[uid] = {"user_id": uid, "mode": "photo" if uid in photo else "builder",
                    "spec": catalogue.clean(row.spec if row else None, uid),
                    "photo_url": service.photo_url(uid, row.photo_version) if row and uid in photo else None}
    return out
