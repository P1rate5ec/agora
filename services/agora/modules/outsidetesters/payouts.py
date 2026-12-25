"""The bounty of an accepted finding: a draft payment agreement in escrow (escrow.api only). Agora never says that
money moved: `payout_state` is "deal" when an agreement exists (its own page shows what was paid) and
"not_arranged" while a bounty is owed without one."""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from agora.core.errors import Conflict, NotFound
from agora.core.groups import require_group_admin

from .common import (
    admin_ids,
    get_finding,
    get_programme,
    is_gone,
    is_owner,
    log,
    notify,
    owner_admin,
    paid_available,
)
from .models import Finding, Programme


def arrange(db: Session, p: Programme, f: Finding, actor_id: str) -> None:
    """Set the amount from the bounty table and draft the agreement. When the arbiter raised the severity of a finding
    that already has one, a second agreement covers the difference."""
    owed = int((p.bounty_table or {}).get(f.severity_final or "", 0))
    before = f.payout_minor or 0
    if owed <= 0:
        f.payout_state = f.payout_state or "none"
        return
    if f.deal_id and owed > before:
        f.payout_minor = owed
        if f.extra_deal_id is None:
            f.extra_deal_id = _deal(db, p, f, actor_id, owed - before)
        if f.extra_deal_id is None:
            f.payout_state = "not_arranged"
        return
    f.payout_minor = owed
    if f.deal_id is None:
        f.deal_id = _deal(db, p, f, actor_id, owed)
    f.payout_state = "deal" if f.deal_id else "not_arranged"


def _deal(db: Session, p: Programme, f: Finding, actor_id: str, amount: int) -> str | None:
    if not paid_available() or is_gone(f.tester_id):
        return None
    from agora.modules.escrow import api as escrow

    admins = admin_ids(db, p.owner_group_id)
    buyer = actor_id if owner_admin(db, p, actor_id) else next(iter(admins), None)
    if buyer is None:
        return None
    try:
        with db.begin_nested():
            deal = escrow.create_deal(db, created_by=buyer, seller_id=f.tester_id, buyer_group_id=p.owner_group_id,
                                      title=f"Bounty: {p.title[:150]}", purpose="other", currency=p.currency,
                                      milestones=[{"amount_minor": amount, "condition": "both_sign_off",
                                                   "description": "Accepted Outside Testers finding"}])
    except HTTPException as exc:
        log.warning("bounty agreement not created for finding %s (%s)", f.id, exc.status_code)
        return None
    try:  # the programme's arbiter also arbitrates the payment; they still have to accept it on the deal page
        with db.begin_nested():
            escrow.nominate_arbiter(db, deal["id"], buyer, p.arbiter_id)
    except HTTPException as exc:
        log.warning("arbiter not nominated on the bounty agreement of finding %s (%s)", f.id, exc.status_code)
    return deal["id"]


def retry(db: Session, pid: str, user_id: str, fid: str) -> Finding:
    """The owner arranges a bounty that could not be arranged when the finding was accepted."""
    p = get_programme(db, pid, user_id)
    f = get_finding(db, p, fid, lock=True)
    if not is_owner(db, p, user_id):
        raise NotFound("finding not found")
    require_group_admin(db, p.owner_group_id, user_id)
    if f.status != "accepted" or f.payout_state != "not_arranged":
        raise Conflict("there is no open bounty to arrange for this finding")
    if not paid_available():
        raise Conflict("payments are not available on this server now; the bounty stays owed")
    had = int((p.bounty_table or {}).get(f.severity_final or "", 0))
    if f.deal_id is None:
        f.deal_id = _deal(db, p, f, user_id, had)
        done = f.deal_id
    else:
        from agora.modules.escrow import api as escrow

        first = int(escrow.deal_status(db, f.deal_id)["total_minor"])
        f.extra_deal_id = done = _deal(db, p, f, user_id, had - first)
    if not done:
        raise Conflict("the payment agreement could not be created; the bounty stays owed")
    f.payout_state = "deal"
    notify(db, f.tester_id, "The payment agreement for your finding is ready", p, f)
    return f
