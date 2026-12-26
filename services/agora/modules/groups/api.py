"""Functions other modules may call."""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sqlalchemy.orm import Session

from agora.core import groups as core
from agora.core.models import Group

from . import membership, service


def group_info(db: Session, group_id: str, viewer_id: str | None = None) -> dict[str, Any]:
    return service.describe(db, core.get_group(db, group_id), viewer_id)


def members_with_names(db: Session, group_id: str) -> list[dict[str, Any]]:
    return service.list_members(db, group_id)


def max_members(db: Session, group_id: str) -> int:
    return service.max_members(core.get_group(db, group_id))


def membership_origin(db: Session, group_id: str, user_id: str) -> dict[str, Any] | None:
    """How the user's CURRENT membership began: {via, by_user_id, chosen, link, joined_at} or None (unknown: treat as
    not chosen). via: created | added | invite | request | system (see states.py); `link` is True for an invite-link
    join (`by_user_id` is then the link's creator). Used by the rule for younger members (N2)."""
    from . import states

    return states.origin(db, group_id, user_id)


def offer_invite(db: Session, group_id: str, user_id: str, invited_by: str) -> str:
    """Create (or return) a pending invite the person must accept, without the connection rule. For system paths that
    must not add people directly (AI rooms, interviews). Returns the invite id."""
    return membership.offer_invite(db, core.get_group(db, group_id), user_id, invited_by).id


def admit(db: Session, group_id: str, user_id: str, *, via: str, by_user_id: str | None = None,
          chosen: bool | None = None, self_join: bool = False) -> None:
    """THE way for another module to add someone to an existing group (never core.groups.add_member): archived, ban,
    removal, reachability, blocks and capacity are checked under the group lock (admission.py), the membership's
    beginning is recorded, and the person's open join request or invite is closed. Raises when they may not join.
    `by_user_id` = who let them in; `self_join` = they walked in on their own (stricter about blocks)."""
    from . import admission

    admission.admit(db, group_id, user_id, via=via, by_user_id=by_user_id, chosen=chosen, self_join=self_join)


def admit_or_invite(db: Session, group_id: str, user_id: str, by_user_id: str) -> str:
    """As `admit`, for a decision made without the person: they join if they had asked to, else they are invited.
    Returns "member" or "invited"."""
    from . import admission

    return admission.admit_or_invite(db, group_id, user_id, by_user_id)


def check_newcomer(db: Session, group_id: str, user_id: str, admin_id: str) -> None:
    """Lock the group and raise unless `admin_id` could admit this person now (used before opening an interview)."""
    from . import admission

    admission.check(db, admission.lock(db, group_id), user_id, admin_id)


def decide_newcomer(db: Session, group_id: str, user_id: str, admin_id: str, approve: bool) -> None:
    """An admin's decision about a newcomer, exactly as on the join request screen: same checks, same lock, and the
    open join request is approved or declined (with the usual cool-down). The caller sends the notice."""
    from . import admission

    admission.decide(db, group_id, user_id, admin_id, approve)


def lock_group(db: Session, group_id: str) -> None:
    """Hold the group row until commit, so two decisions about the same group run one after the other."""
    from . import admission

    admission.lock(db, group_id)


def record_origin(db: Session, group_id: str, user_id: str, via: str, by_user_id: str | None, chosen: bool) -> None:
    """Record how a membership began (see membership_origin) when another module adds a member. Call right after
    adding them. `via` also accepts the older names direct (= added) and join_request (= request)."""
    from . import states

    states.record_join(db, group_id, user_id, via, by_user_id=by_user_id, chosen=chosen)


def is_removed(db: Session, group_id: str, user_id: str) -> bool:
    """True if a group admin removed (or banned) the user and no admin has let them back in (N14)."""
    from . import states

    return states.was_removed(db, group_id, user_id)


def blocked_by_a_member(db: Session, group_id: str, user_id: str) -> bool:
    """True if a current member of the group blocked the user (N14)."""
    return membership.blocked_by_a_member(db, group_id, user_id)


def is_invite_pending(db: Session, invite_id: str) -> bool:
    """Is this invitation still waiting for an answer? (No e-mail about one that was answered, revoked or removed.)"""
    from .models import GroupInvite

    inv = db.get(GroupInvite, invite_id)
    return inv is not None and inv.status == "pending"


def has_pending_join_request(db: Session, group_id: str, user_id: str) -> bool:
    """True if the user asked to join the group and no admin has decided yet."""
    from sqlalchemy import select

    from .models import GroupJoinRequest

    return db.execute(select(GroupJoinRequest.id).where(
        GroupJoinRequest.group_id == group_id, GroupJoinRequest.user_id == user_id,
        GroupJoinRequest.status == "pending").limit(1)).first() is not None


def membership_state(db: Session, group_id: str, user_id: str) -> str:
    """banned | member | invited | pending | removed | none (the person's own state towards the group)."""
    from . import states

    return states.state_of(db, group_id, user_id)


def membership_states(db: Session, group_ids: Iterable[str], user_id: str) -> dict[str, str]:
    """`membership_state` for many groups, in a fixed number of queries (lists and search)."""
    from . import batch

    return batch.states_of(db, group_ids, user_id)


def membership_provenance(db: Session, group_id: str, user_id: str) -> dict[str, Any] | None:
    """How the current membership started: {via, by_user_id, link, vetted} or None when not a member. `vetted`: an
    admin, the creator or a direct inviter picked this person (a link holder was not). The rule for younger members
    uses `membership_origin` (`chosen` plus its own conditions), not `vetted`."""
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


def off_kinds() -> set[str]:
    """Group kinds whose owning module is switched off now (origin.py): such groups are not listed or opened."""
    from . import origin

    return origin.off_kinds()


def is_shown(group: Group | None, hidden_kinds: set[str] | None = None) -> bool:
    """False for a missing group or one whose owning module is off (`hidden_kinds` = a precomputed `off_kinds()`)."""
    from . import origin

    return origin.shown(group, hidden_kinds)


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    """For the account export: the person's own membership states and provenance."""
    from . import states

    return states.export_user_data(db, user_id)
