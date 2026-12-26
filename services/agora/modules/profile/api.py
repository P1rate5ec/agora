"""Functions other modules may call. See README.md."""
from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from . import handles as _handles
from . import mirror as _mirror
from . import persona as _persona
from . import service, stages


def get_profile(db: Session, user_id: str) -> dict[str, Any] | None:
    """Raw profile (no visibility filtering) for internal use: matching, agents' owner view. None if never saved."""
    row = service.get_row(db, user_id)
    return service.to_dict(row) if row else None


def stage_label(value: object) -> str:
    """What to show a member for a stored career stage ("" when not set); older spellings read as current ones."""
    return stages.label(value)


def profile_text(db: Session, user_id: str) -> str:
    """Text used for embeddings. Fields the person marked private are left out."""
    return service.text_for_embedding(db, user_id)


def matchable_profile(db: Session, user_id: str) -> dict[str, Any] | None:
    """The fields the member lets matching use (every field not marked private). None if never saved."""
    return service.matching_view(db, user_id)


def hidden_from_matching(db: Session, user_id: str) -> bool:
    """True when every research field is private: the member is not suggested and not found by meaning."""
    return service.hidden_from_matching(db, user_id)


def hidden_from_matching_ids(db: Session, user_ids: Iterable[str]) -> set[str]:
    """`hidden_from_matching` for many members (one query)."""
    return service.hidden_from_matching_ids(db, user_ids)


def public_profile_text(db: Session, user_id: str) -> str:
    """Text of the fields a signed-out stranger may see (younger members: empty)."""
    return service.public_text(db, user_id)


def visible_profile(db: Session, user_id: str, viewer_id: str | None) -> dict[str, Any] | None:
    """The profile as `viewer_id` may see it (None if missing or blocked)."""
    return service.visible(db, user_id, viewer_id)


def visible_names(db: Session, user_ids: list[str] | set[str], viewer_id: str) -> dict[str, str]:
    """{user_id: display name as `viewer_id` may see it} for many members in a fixed number of queries; members the
    viewer may not see (a block either way, or not reachable at all) are left out."""
    from . import names

    return names.visible_names(db, user_ids, viewer_id)


def visible_cards(db: Session, user_ids: list[str] | set[str], viewer_id: str,
                  fields: tuple[str, ...] = ()) -> dict[str, dict[str, Any]]:
    """{user_id: {user_id, display_name, <each of `fields` the viewer may see>}} for many members in a fixed number of
    queries (author cards in lists); members the viewer may not see are left out."""
    from . import names

    return names.visible_cards(db, user_ids, viewer_id, fields)


def listed_for_matches(db: Session, user_ids: list[str] | set[str], fields: tuple[str, ...]) -> dict[str, dict[str, Any]]:
    """{user_id: {field: items}}: of `fields`, those each adult keeps at the level "public" or "matches", and of those
    only items from Agora's own list (`GET /profile/taxonomy`), never words a member typed themselves. For the match
    card's "you both list" (matching/overlap.py), which names only items the reader lists too. Younger members and
    people without a profile are left out. The caller checks blocks and who may be shown at all."""
    from . import names

    return names.listed_for_matches(db, user_ids, fields)


def viewer_follows(db: Session, viewer_id: str, user_ids: list[str]) -> dict[str, bool]:
    """{user_id: bool} "does the viewer follow them on the feed", one engine read for the whole batch (<= 100 ids)."""
    from . import follows

    return follows.viewer_follows(db, viewer_id, user_ids)


def agent_profile(db: Session, user_id: str) -> dict[str, Any] | None:
    """Only the fields the person allowed their AI agent to share (agent_shareable)."""
    return service.agent_view(db, user_id)


def name_skeleton(text: str) -> str:
    """The form chosen names and addresses are compared in (handles.skeleton)."""
    return _handles.skeleton(text)


def mixes_scripts(text: str) -> bool:
    """A word of `text` uses letters of two alphabets (handles.mixes_scripts)."""
    return _handles.mixes_scripts(text)


def has_invisible(text: str) -> bool:
    return any(_handles.is_blank(c) for c in text)


def persona_for(db: Session, user_id: str) -> dict[str, Any] | None:
    """{persona_id, pen_name, badges, is_pseudonym} for the user's pen name, or None. Never includes the real identity."""
    return _persona.persona_for(db, user_id)


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    row = service.get_row(db, user_id)
    out: dict[str, Any] = {"profile": service.full_view(row) if row else None, "onboarding": row.onboarding if row else None}
    try:
        out["persona"] = _persona.mine(db, user_id)
    except Exception:  # noqa: BLE001 - no pen name
        out["persona"] = None
    return out


def onboarding_finished(db: Session) -> dict[str, datetime]:
    """{member id: when they finished onboarding}, for the anonymous launch totals (staffaudit/launch.py). A profile
    completed step by step, without the final "finish", counts from its last change."""
    from . import onboarding

    return onboarding.finished_times(db)


def reconcile_mirrors(db: Session) -> dict[str, int]:
    """Job: re-send each member's public profile to the chat and feed engines once a day (audit N13)."""
    return _mirror.reconcile_mirrors(db)


PERIODIC_JOBS = [("profile.reconcile_mirrors", reconcile_mirrors, 3600)]
