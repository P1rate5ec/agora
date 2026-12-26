"""Contact checks for many members at once (lists and search), in a fixed number of queries.

`requestable_ids(db, sender, targets)` gives the same answer as `{t for t in targets if safety.can_request(db, sender,
t)[0]}`: reachable, no block either way, the rule for younger members, and the target's contact preferences. Only the
rare cases fall back to a per-member check: a younger member (the pair rule), a target whose preference is "people in my
field" with outside requests refused, and accounts whose age state needs the hold table."""
from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.models import GroupMember, User

from . import reach, safety, service
from .models import ContactPrefs


def minor_ids(db: Session, user_ids: Iterable[str]) -> set[str]:
    """The younger members among `user_ids` (safety.is_minor), one query for adults and checked accounts."""
    ids = {u for u in user_ids if u}
    if not ids:
        return set()
    out: set[str] = set()
    for u in db.scalars(select(User).where(User.id.in_(ids))):
        if u.is_agent or (not u.adult_confirmed and not u.age_checked):
            if safety.is_minor(db, u.id):  # an agent goes with its owner; an unchecked account may be held
                out.add(u.id)
        elif not u.adult_confirmed:
            out.add(u.id)
    return out


def _shared_group_ids(db: Session, sender: str, targets: set[str]) -> set[str]:
    """Targets who share a group with `sender` (safety.share_group: self-join groups do not count)."""
    from agora.core import groups

    mine = [g.id for g in groups.groups_of(db, sender) if g.kind not in safety.SELF_JOIN_KINDS]
    if not mine or not targets:
        return set()
    return set(db.scalars(select(GroupMember.user_id).where(
        GroupMember.group_id.in_(mine), GroupMember.user_id.in_(targets), GroupMember.left_at.is_(None))))


def requestable_ids(db: Session, sender: str, targets: Iterable[str]) -> set[str]:
    targets = {t for t in targets if t and t != sender}
    if not targets or not reach.is_reachable(db, sender):
        return set()
    cand = reach.reachable_ids(db, targets) - service.blocked_ids(db, sender)
    if not cand:
        return set()
    minors = minor_ids(db, cand)
    sender_minor = safety.is_minor(db, sender)
    prefs = {p.user_id: p for p in db.scalars(select(ContactPrefs).where(ContactPrefs.user_id.in_(cand)))}
    shared: set[str] | None = None
    ok: set[str] = set()
    for t in cand:
        if t in minors and not sender_minor and not safety.teen_pair_allowed(db, sender, t):
            continue
        row = prefs.get(t)
        allow = row.allow if row else ("groups" if t in minors else "everyone")
        outside = row.outside if row else "filter"
        if allow == "everyone" or outside == "filter":  # outside requests are filtered, not refused: still True
            ok.add(t)
            continue
        if allow == "groups":
            if shared is None:
                shared = _shared_group_ids(db, sender, cand)
            if t in shared:
                ok.add(t)
        elif allow == "fields" and safety._share_field(db, sender, t):
            ok.add(t)
    return ok


def may_reach_ids(db: Session, a: str, others: Iterable[str]) -> set[str]:
    """`{b for b in others if safety.may_reach(db, a, b)}` in a fixed number of queries; only a younger/adult pair is
    asked one by one."""
    ids = {b for b in others if b}
    out = ids & {a}
    ids -= {a}
    if not ids or not reach.is_reachable(db, a):
        return out
    cand = reach.reachable_ids(db, ids) - service.blocked_ids(db, a)
    minors = minor_ids(db, cand | {a})
    return out | {b for b in cand if (b in minors) == (a in minors) or safety.teen_pair_allowed(db, a, b)}
