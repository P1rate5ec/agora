"""Who may see whom, through moderation.api and profile.api."""
from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy.orm import Session


def may_reach(db: Session, a: str, b: str) -> bool:
    from agora.modules.moderation import api as mod

    return mod.may_reach(db, a, b)


def is_blocked(db: Session, a: str, b: str) -> bool:
    from agora.modules.moderation import api as mod

    return mod.is_blocked(db, a, b)


def blocked(db: Session, user_id: str) -> set[str]:
    from agora.modules.moderation import api as mod

    return mod.blocked_ids(db, user_id)


def reachable(db: Session, user_ids: Iterable[str]) -> set[str]:
    from agora.modules.moderation import api as mod

    return mod.reachable_ids(db, set(user_ids))


def quieted(db: Session, user_id: str) -> set[str]:
    """People `user_id` muted or restricted: their thank-yous arrive silently and out of sight."""
    from agora.modules.moderation import api as mod

    return mod.muted_ids(db, user_id) | mod.restricted_ids(db, user_id)


def cards(db: Session, user_ids: Iterable[str], viewer_id: str) -> dict[str, dict]:
    """{id: {display_name, fields?}} as the viewer may see them; {} when profile is unavailable."""
    ids = set(user_ids)
    if not ids:
        return {}
    try:
        from agora.modules.profile import api as profile

        return profile.visible_cards(db, ids, viewer_id, ("fields",))
    except Exception:  # noqa: BLE001 - no names rather than no list
        return {}
