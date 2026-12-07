"""Functions other modules may call."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core import groups as core
from agora.core.models import Group

from . import service


def group_info(db: Session, group_id: str, viewer_id: str | None = None) -> dict[str, Any]:
    return service.describe(db, core.get_group(db, group_id), viewer_id)


def members_with_names(db: Session, group_id: str) -> list[dict[str, Any]]:
    return service.list_members(db, group_id)


def max_members(db: Session, group_id: str) -> int:
    return service.max_members(core.get_group(db, group_id))


def membership_state(db: Session, group_id: str, user_id: str) -> str:
    """banned | member | invited | pending | removed | none (the person's own state towards the group)."""
    from . import states

    return states.state_of(db, group_id, user_id)


def membership_provenance(db: Session, group_id: str, user_id: str) -> dict[str, Any] | None:
    """How the current membership started: {via, by_user_id, link, vetted} or None when not a member. For the teen
    rule (third-pass N2): count only `vetted` memberships as "sharing a group"."""
    from . import states

    return states.provenance(db, group_id, user_id)


def is_public(db: Session, group_id: str) -> bool:
    """Listed in the public directory (and so findable in search by non-members)."""
    from . import discovery

    return discovery.listable(core.get_group(db, group_id), set())


def is_listed(group: Group, hidden_creators: set[str]) -> bool:
    """Public, open, listable kind, and not created by someone in `hidden_creators` (the viewer's blocks)."""
    from . import discovery

    return discovery.listable(group, hidden_creators)


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    """For the account export: the person's own membership states and provenance."""
    from . import states

    return states.export_user_data(db, user_id)
