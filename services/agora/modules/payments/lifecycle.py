"""What happens to shares and plans when a person leaves, an account is deleted or a group is archived.

Financial records (postings, checkouts, settled shares) are kept: they are the account of where money went. Open asks
are cancelled, so nobody is asked to pay for a group they are not in.
"""
from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from agora.core.models import GroupMember
from agora.core.notify import notify

from . import splits
from .models import Checkout, ContributionRequest, SplitPlan


def _admins(db: Session, group_id: str) -> list[str]:
    return list(db.execute(select(GroupMember.user_id).where(
        GroupMember.group_id == group_id, GroupMember.left_at.is_(None), GroupMember.role == "admin")).scalars())


def member_left(db: Session, group_id: str, user_id: str) -> int:
    n = splits.cancel_open(db, ContributionRequest.group_id == group_id, ContributionRequest.user_id == user_id)
    for p in db.execute(select(SplitPlan).where(SplitPlan.group_id == group_id, SplitPlan.active.is_(True),
                                                SplitPlan.cancelled_at.is_(None))).scalars():
        if p.payer_user_id == user_id or user_id in (p.shares_bps or {}):
            for uid in _admins(db, group_id):
                if uid != user_id:
                    notify(db, uid, "payments.plan_uncovered", "A split plan is no longer fully covered",
                           "Someone with a share left the group. Nobody else pays more because of it: "
                           "open the group's wallet to change the plan.", {"plan_id": p.id, "group_id": group_id})
    return n


def group_archived(db: Session, group_id: str) -> int:
    db.execute(update(SplitPlan).where(SplitPlan.group_id == group_id, SplitPlan.active.is_(True))
               .values(active=False).execution_options(synchronize_session="fetch"))
    return splits.cancel_open(db, ContributionRequest.group_id == group_id)


def account_deleted(db: Session, user_id: str) -> None:
    splits.cancel_open(db, ContributionRequest.user_id == user_id)
    # links to hosted payment pages may carry the payer's details at the partner: not needed once the account is gone
    db.execute(update(Checkout).where(Checkout.payer_user_id == user_id, Checkout.url != "").values(url="")
               .execution_options(synchronize_session="fetch"))
    db.flush()
