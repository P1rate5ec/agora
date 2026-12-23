"""The one door into an existing group: every path that makes someone a member goes through `admit`.

Join requests, group interviews, invites, invite links, votes, Missing Piece, team invites, co-op councils, paper
rooms, post discussions, AI rooms and the group assistant all call it (other modules through `groups.api.admit`), so
none of them can skip a check. Under the group row lock, in this order:

1. the group is not archived;
2. an existing member stays as they are (idempotent: nothing is re-recorded);
3. the person (or an agent's owner) may be reached at all: active and past the age check;
4. a ban always stands; a removal is lifted only by a current admin's own step (`by_user_id`), never by a link, a
   self-service join or a plain member's invite (third-pass N14);
5. blocks: nobody a current member blocked, no block either way with the person who admits or adds them and, for
   self-service joins (`self_join`: nobody looks at them), no block either way with any member;
6. there is a free seat.

Then the member is added, how the membership began is recorded, and every other open way in (pending join request or
invite) is closed in the same transaction. tests/groups/test_admission_matrix.py runs all paths against all rules and
fails when a module adds members without coming through here."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups as core
from agora.core.errors import Conflict, Forbidden
from agora.core.ids import utcnow
from agora.core.models import Group, GroupMember

from . import membership as ms
from . import service, states
from .models import GroupInvite, GroupJoinRequest

CANNOT_JOIN = "you cannot join this group"


def lock(db: Session, group_id: str) -> Group:
    """Take the group row lock and return the group as it is now (another admin may just have archived it)."""
    group = core.get_group(db, group_id)
    service._lock_group(db, group_id)
    db.flush()
    db.refresh(group, ["status", "meta", "ai_policy"])
    return group


def check(db: Session, group: Group, user_id: str, by_user_id: str | None = None, *, self_join: bool = False) -> None:
    """Raise unless `user_id` may become a member now. Call with the group locked (`lock`)."""
    if group.status == "archived":
        raise Conflict("group is archived")
    service._user(db, user_id)  # NotFound: banned, closed, paused, or not past the age check
    no = CANNOT_JOIN if self_join else service.NOT_POSSIBLE
    if self_join:
        if states.was_removed(db, group.id, user_id) or states.blocked_with_a_member(db, group.id, user_id):
            raise Forbidden(no)  # one answer for a ban, a removal and a block
    else:
        states.refuse_if_banned(db, group.id, user_id)
        if states.was_removed(db, group.id, user_id) and (
                not by_user_id or service._active_role(db, group.id, by_user_id) != "admin"):
            raise Forbidden("only a group admin can bring back someone who was removed")
        if ms.blocked_by_a_member(db, group.id, user_id):
            raise Forbidden(no)
    service._check_capacity(db, group)


def admit(db: Session, group_id: str, user_id: str, *, via: str, by_user_id: str | None = None,
          chosen: bool | None = None, link_id: str | None = None, self_join: bool = False) -> GroupMember:
    """Make `user_id` a member, or raise. `via` is the provenance (states.py); `by_user_id` is who let them in.
    `self_join`: the person walked in on their own (link, paper room, post discussion)."""
    group = lock(db, group_id)
    existing = core.membership(db, group_id, user_id)
    if existing is not None and group.status != "archived":
        close_open_ways_in(db, group_id, user_id, True, by_user_id)
        return existing
    if (by_user_id and by_user_id != user_id and not self_join and states.VIA_ALIASES.get(via, via) != "invite"
            and service.is_blocked(db, by_user_id, user_id)):
        raise Forbidden("not possible between these users")
    check(db, group, user_id, by_user_id, self_join=self_join)
    member = core.add_member(db, group_id, user_id)
    states.record_join(db, group_id, user_id, via, by_user_id=by_user_id, link_id=link_id, chosen=chosen)
    close_open_ways_in(db, group_id, user_id, True, by_user_id)
    return member


def admit_or_invite(db: Session, group_id: str, user_id: str, by_user_id: str) -> str:
    """For a decision made without the person (a vote): someone who asked to join becomes a member; anyone else gets
    an invite they must accept. The checks are the same and run now in both cases. Returns member | invited."""
    group = lock(db, group_id)
    if core.is_member(db, group_id, user_id) or pending_request(db, group_id, user_id) is not None:
        admit(db, group_id, user_id, via="request", by_user_id=by_user_id)
        return "member"
    if service.is_blocked(db, by_user_id, user_id):
        raise Forbidden("not possible between these users")
    check(db, group, user_id, by_user_id)
    ms.offer_invite(db, group, user_id, by_user_id)
    return "invited"


def pending_request(db: Session, group_id: str, user_id: str) -> GroupJoinRequest | None:
    return db.execute(select(GroupJoinRequest).where(
        GroupJoinRequest.group_id == group_id, GroupJoinRequest.user_id == user_id,
        GroupJoinRequest.status == "pending").limit(1)).scalar_one_or_none()


def close_open_ways_in(db: Session, group_id: str, user_id: str, admitted: bool, decided_by: str | None) -> None:
    """Answer the person's pending join request (approved or declined; a decline starts the usual cool-down) and,
    when they are in, use up their pending invites: a stale one must not let them back in after a removal."""
    for req in db.execute(select(GroupJoinRequest).where(
            GroupJoinRequest.group_id == group_id, GroupJoinRequest.user_id == user_id,
            GroupJoinRequest.status == "pending")).scalars():
        req.status, req.decided_by = ("approved" if admitted else "declined"), decided_by
    if admitted:
        for inv in db.execute(select(GroupInvite).where(
                GroupInvite.group_id == group_id, GroupInvite.user_id == user_id,
                GroupInvite.status == "pending")).scalars():
            inv.status, inv.decided_at = "accepted", utcnow()
    db.flush()


def decide(db: Session, group_id: str, user_id: str, admin_id: str, approve: bool) -> GroupMember | None:
    """An admin's yes or no to a newcomer: the join request screen and the group interview both end here. The admin
    is checked again under the lock (they may just have been demoted). The caller sends its own notice."""
    group = lock(db, group_id)
    service._require_admin_now(db, group_id, admin_id)
    if group.status == "archived":
        raise Conflict("group is archived")
    if approve:
        return admit(db, group_id, user_id, via="request", by_user_id=admin_id)
    close_open_ways_in(db, group_id, user_id, False, admin_id)
    return None
