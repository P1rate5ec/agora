"""When an adult and a younger member (13-17) "share a group" for the protective rule (third-pass audit N2).

A shared group counts only when the younger member chose it and the adult did not manufacture it:
- the group is a lasting group: not self-join (discuss), not an interview, AI room or paper room channel, not archived;
- the adult did not create it;
- the younger member's membership began with their own step (created it, accepted an invite, redeemed an invite
  link, or their own join request was approved; `groups.api.membership_origin(...)["chosen"]`), and not through an
  invite or an invite link from that adult;
- and either the younger member let the adult in personally (a direct invite, or approving their join request as a
  group admin; an invite LINK the younger member made does not count, since links can be forwarded), or the adult was
  already a member when the younger member joined and the younger member has been in the group for at least
  `MIN_SHARED` (default 72 hours; AGORA_TEEN_GROUP_MIN_HOURS).

A younger member redeeming an invite link chose to join, so the membership is "chosen", but it counts only after all
the other conditions above (an adult who arrived later, the link's creator, or the group's creator never qualify).

Memberships with no recorded origin (made before this rule, or by modules that add members directly) never count.
Being connected (an accepted connect request) still allows contact, as before.
"""
from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from agora.core import groups as core
from agora.core.ids import utcnow

NON_COUNTING_KINDS = frozenset({"discuss", "interview", "ai_room", "paper_room"})


def min_shared() -> timedelta:
    try:
        return timedelta(hours=max(0, int(os.environ.get("AGORA_TEEN_GROUP_MIN_HOURS", "72"))))
    except ValueError:
        return timedelta(hours=72)


def _aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=UTC) if dt is not None and dt.tzinfo is None else dt


def _origins():
    try:
        from agora.modules.groups import api
    except ImportError:
        return None
    return getattr(api, "membership_origin", None)


def chosen_shared_group(db: Session, adult_id: str, minor_id: str) -> bool:
    origin_of = _origins()
    if origin_of is None:
        return False  # fail closed: without provenance no group counts
    now = _aware(utcnow())
    for g in core.groups_of(db, minor_id):
        if g.kind in NON_COUNTING_KINDS or g.status == "archived" or g.created_by == adult_id:
            continue
        if not core.is_member(db, g.id, adult_id):
            continue
        mine = origin_of(db, g.id, minor_id)
        if not mine or not mine["chosen"] or (mine["via"] == "invite" and mine["by_user_id"] == adult_id):
            continue
        theirs = origin_of(db, g.id, adult_id)
        if (theirs and theirs["via"] in ("invite", "request") and theirs["by_user_id"] == minor_id
                and not theirs.get("link", False)):
            return True  # the younger member let this adult in themselves
        adult_m = core.membership(db, g.id, adult_id)
        a_joined, m_joined = _aware(adult_m.joined_at if adult_m else None), _aware(mine["joined_at"])
        if a_joined is None or m_joined is None or a_joined > m_joined:
            continue  # the adult arrived after the younger member: not something the younger member chose
        if now - m_joined >= min_shared():
            return True
    return False
