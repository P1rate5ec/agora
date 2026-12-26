"""Split plans and shares. Group admins decide (or the group votes, when its charter says money needs a vote)."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import groups
from agora.core.auth import Principal, get_principal, require_adult_human
from agora.core.db import get_db
from agora.core.errors import BadRequest, Conflict
from agora.core.ids import utcnow
from agora.core.models import Group

from . import checkout as co
from . import currencies, ledger, plans, splits, staffwork
from .access import admin_plan, member_contribution
from .models import Checkout, SplitPlan
from .schemas import ContributionCheckoutIn, PlanIn, PlanPatch
from .webonly import web_only

router = APIRouter(prefix="/payments", tags=["payments"])
REUSE_CHECKOUT = timedelta(minutes=30)


def charter_requires_vote(db: Session, group_id: str) -> bool:
    """True when the group's charter money rule asks for a vote/agreement (governance module, lazily)."""
    try:
        from agora.modules.governance import api as gov
        rule = str(gov.charter_rules(db, group_id).get("money", "")).lower()
    except (ImportError, AttributeError):
        return False
    except HTTPException:  # governance is switched off
        return False
    return any(w in rule for w in ("vote", "agree", "consent"))


def _governed(db: Session, group_id: str, p: Principal, payload: dict, title: str) -> JSONResponse | None:
    """If the group's charter puts money rules to a vote, open a proposal instead of applying the change."""
    if not charter_requires_vote(db, group_id):
        return None
    from agora.modules.governance import api as gov

    from .handlers import GOV_ACTION

    proposal = gov.propose(db, group_id, p.user_id, GOV_ACTION, payload, title=title[:300])
    pid = proposal.get("id") or proposal.get("proposal_id")
    return JSONResponse(status_code=202, content={"status": "proposed", "proposal_id": pid})


HOW = {"equal": "split equally", "single": "paid by one member", "custom": "with agreed shares"}


def _terms(mode: str, amount: int, currency: str) -> str:
    return f"{currencies.format_minor(amount, currency)} a month, {HOW[mode]}"


@router.get("/groups/{group_id}/plans")
def list_plans(group_id: str, db: Session = Depends(get_db), p: Principal = Depends(get_principal)) -> list[dict]:
    """Running plans first, then paused, then cancelled ones; newest first within each."""
    groups.require_member(db, group_id, p.user_id)
    rows = db.execute(select(SplitPlan).where(SplitPlan.group_id == group_id)
                      .order_by(SplitPlan.created_at.desc()).limit(100)).scalars().all()
    order = {"active": 0, "paused": 1, "cancelled": 2}
    return sorted((splits.plan_dict(db, r) for r in rows), key=lambda d: order[d["status"]])


@router.post("/groups/{group_id}/plans/preview")
def preview_plan(group_id: str, body: PlanIn, db: Session = Depends(get_db),
                 p: Principal = Depends(require_adult_human)) -> dict:
    """Exactly what each person would pay; stores nothing."""
    groups.require_member(db, group_id, p.user_id)
    return {**plans.preview(db, group_id, **body.model_dump()), "needs_vote": charter_requires_vote(db, group_id)}


@router.post("/groups/{group_id}/plans", status_code=201)
def create_plan(group_id: str, body: PlanIn, db: Session = Depends(get_db), p: Principal = Depends(require_adult_human)):
    groups.require_group_admin(db, group_id, p.user_id)
    data = body.model_dump()
    plans.preview(db, group_id, **data)  # a vote is never opened on a plan that cannot be applied
    if not plans.group_open(db, group_id):
        raise Conflict("this group is archived")
    gov = _governed(db, group_id, p, {"action": "create", "group_id": group_id, "plan": data},
                    f"New split plan \"{body.name}\": "
                    f"{_terms(body.mode, body.monthly_amount_minor, currencies.clean(body.currency))}")
    if gov is not None:
        return gov
    return splits.plan_dict(db, splits.create_plan(db, group_id, p.user_id, **data))


def _change_title(plan: SplitPlan, changes: dict[str, Any], currency: str) -> str:
    if set(changes) == {"active"}:
        return f"{'Resume' if changes['active'] else 'Pause'} the split plan \"{plan.name}\""
    terms = _terms(changes.get("mode", plan.mode), changes.get("monthly_amount_minor", plan.monthly_amount_minor), currency)
    return f"Change the split plan \"{plan.name}\": {terms}"


@router.patch("/plans/{plan_id}")
def patch_plan(plan_id: str, body: PlanPatch, db: Session = Depends(get_db), p: Principal = Depends(require_adult_human)):
    """New terms count from the next month that opens. `active` false pauses, true resumes."""
    plan = admin_plan(db, plan_id, p)
    changes = plans.check_change(db, plan, body.model_dump(exclude_unset=True))
    if not changes:
        raise BadRequest("nothing to change")
    currency = ledger.get_wallet(db, plan.wallet_id).currency
    gov = _governed(db, plan.group_id, p, {"action": "update", "plan_id": plan_id, "changes": changes},
                    _change_title(plan, changes, currency))
    if gov is not None:
        return gov
    return splits.plan_dict(db, splits.update_plan(db, plan, changes))


@router.delete("/plans/{plan_id}")
def delete_plan(plan_id: str, db: Session = Depends(get_db), p: Principal = Depends(require_adult_human)):
    """Cancel for good: no new months, and shares nobody has paid yet are no longer asked for."""
    plan = admin_plan(db, plan_id, p)
    if plan.cancelled_at is None:
        gov = _governed(db, plan.group_id, p, {"action": "cancel", "plan_id": plan_id},
                        f"Cancel the split plan \"{plan.name}\"")
        if gov is not None:
            return gov
        splits.cancel_plan(db, plan)
    return {"status": "deactivated"}


@router.get("/groups/{group_id}/contributions")
def list_contributions(group_id: str, period: str | None = Query(None, max_length=7), db: Session = Depends(get_db),
                       p: Principal = Depends(get_principal)) -> list[dict]:
    groups.require_member(db, group_id, p.user_id)
    return splits.contribution_dicts(db, splits.contributions(db, group_id, period))


@router.get("/me/contributions")
def my_contributions(db: Session = Depends(get_db), p: Principal = Depends(get_principal)) -> list[dict]:
    """My own open shares in every group I am in."""
    rows = splits.owed_by(db, p.user_id)
    names = dict(db.execute(select(Group.id, Group.name).where(Group.id.in_({r.group_id for r in rows}))).all())
    return [{**d, "group_name": names.get(d["group_id"], "")} for d in splits.contribution_dicts(db, rows)]


@router.post("/groups/{group_id}/contributions/open")
def open_contributions(group_id: str, period: str | None = Query(None, max_length=7), db: Session = Depends(get_db),
                       p: Principal = Depends(require_adult_human)) -> dict:
    groups.require_group_admin(db, group_id, p.user_id)
    period = splits.check_period(period)
    rows = db.execute(select(SplitPlan).where(SplitPlan.group_id == group_id, SplitPlan.active.is_(True),
                                              SplitPlan.cancelled_at.is_(None)).order_by(SplitPlan.id)).scalars().all()
    opened = sum(splits.open_period(db, pl, period) for pl in rows)
    if opened:
        splits.send_reminders(db, period, group_id=group_id)
    return {"opened": opened, "period": period}


@router.post("/contributions/{contribution_id}/checkout", dependencies=[Depends(web_only)])
def contribution_checkout(contribution_id: str, body: ContributionCheckoutIn, db: Session = Depends(get_db),
                          p: Principal = Depends(require_adult_human)) -> dict:
    """The member themselves, or any member of the group as a sponsor ("anyone may pay someone else's share")."""
    r = member_contribution(db, contribution_id, p)
    if r.status != "open":
        raise BadRequest("contribution is already settled")
    # Pressing "Pay" twice leads back to the same payment page instead of a second one that could be paid as well.
    again = db.execute(select(Checkout).where(
        Checkout.contribution_id == r.id, Checkout.payer_user_id == p.user_id, Checkout.status == "pending",
        Checkout.method == body.method, Checkout.url != "", Checkout.created_at >= utcnow() - REUSE_CHECKOUT)
        .order_by(Checkout.created_at.desc()).limit(1)).scalar_one_or_none()
    if again is not None:
        return {**co.checkout_dict(again), "notice": co.NOT_CUSTODY}
    co.limit_open_checkouts(db, p.user_id)
    out = co.create_checkout(db, r.wallet_id, p.user_id, r.amount_minor, body.method, contribution_id=r.id)
    return {**out, "notice": co.NOT_CUSTODY}


@router.post("/contributions/{contribution_id}/pay-from-wallet")
def pay_from_wallet(contribution_id: str, db: Session = Depends(get_db), p: Principal = Depends(require_adult_human)) -> dict:
    """Pay a share (one's own, or as a sponsor) with money already in one's personal wallet."""
    r = member_contribution(db, contribution_id, p)
    if not splits.pay_from_wallet(db, r.id, p.user_id):
        raise BadRequest("your wallet does not hold enough for this share")
    return splits.contribution_dicts(db, [r])[0]


@router.post("/contributions/{contribution_id}/waive")
def waive(contribution_id: str, db: Session = Depends(get_db), p: Principal = Depends(require_adult_human)) -> dict:
    r = member_contribution(db, contribution_id, p)
    groups.require_group_admin(db, r.group_id, p.user_id)
    return splits.contribution_dicts(db, [splits.waive(db, r.id, p.user_id)])[0]


@router.post("/contributions/{contribution_id}/cover-from-pool", status_code=202)
def cover_from_pool(contribution_id: str, db: Session = Depends(get_db), p: Principal = Depends(require_adult_human)) -> dict:
    """Ask the pay-it-forward pool to cover a share. Agora staff decide: the pool holds other people's donations."""
    r = member_contribution(db, contribution_id, p)
    groups.require_group_admin(db, r.group_id, p.user_id)
    return splits.contribution_dicts(db, [staffwork.request_pool(db, r.id, p.user_id)])[0]
