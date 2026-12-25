"""Disputes: open, add to the case, take back, name a mediator, decide, divide the money. Re-exported by settlement.py.

Who decides: the arbiter both sides named; else the governance ladder; else (governance off) staff or a mediator they
name. An arbiter who stays silent for `EscrowConfig.arbiter_days`, left Agora or got a tie to a side can be replaced
by staff. Both sides can also end any dispute themselves by agreeing on a split (agreement.py)."""
from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow

from . import compliance, divide, money, payout
from .base import _expect, _notify, already_done, locked, milestones, person_ok, record, role_of, tell
from .delivery import clean_hashes
from .finish import _maybe_finish
from .killswitch import require_payments_open
from .models import EscrowDeal, EscrowDispute, EscrowDisputeNote

log = logging.getLogger("agora.escrow")
MAX_NOTES = 20  # per side: a case is a few statements, not a chat


def open_dispute(db: Session, deal_id: str, user_id: str, statement: str, file_hashes: list[str] | None = None) -> dict:
    deal, role = locked(db, deal_id, user_id)
    if deal.state == "disputed":
        return {"deal_id": deal.id, "dispute_id": deal.dispute_id, "state": deal.state}
    _expect(deal, "funded", "in_progress")
    hashes = clean_hashes(file_hashes)
    parties = [p for p in (deal.buyer_id, deal.seller_id) if p]
    arb = (deal.meta or {}).get("arbiter") or {}
    dispute_id, via = None, "local"
    if arb.get("status") == "accepted":  # the named arbiter decides; governance ladder is the fallback only
        via = "arbiter"
    else:
        dispute_id = _open_with_governance(db, deal, user_id, parties, statement)
        via = "governance" if dispute_id else "local"
    if not dispute_id:
        dispute_id = _open_local(db, deal, user_id, statement, arb.get("user_id") if via == "arbiter" else None)
    deal.dispute_id = dispute_id
    db.add(EscrowDisputeNote(deal_id=deal.id, dispute_id=dispute_id, author_id=user_id, role=role,
                             text=statement[:5000], file_hashes=hashes))
    record(db, deal, user_id, "disputed", "disputed", dispute_id=dispute_id, via=via)
    tell(db, deal, ("buyer", "seller", "arbiter"), "escrow_disputed", "A deal is in dispute")
    return {"deal_id": deal.id, "dispute_id": dispute_id, "via": via, "state": deal.state}


def _open_local(db: Session, deal: EscrowDeal, opened_by: str, statement: str, decides: str | None) -> str:
    local = EscrowDispute(deal_id=deal.id, opened_by=opened_by, statement=statement[:5000], mediator_id=decides)
    db.add(local)
    db.flush()
    return local.id


def _open_with_governance(db: Session, deal: EscrowDeal, user_id: str, parties: list[str], statement: str) -> str | None:
    try:
        from .settlement import _governance

        governance = _governance()
        with db.begin_nested():  # its failure must not poison ours
            try:
                res = governance.open_dispute(db, user_id, "escrow_deal", deal.id, parties, statement[:5000], money=True)
            except TypeError:  # older signature without the money flag
                res = governance.open_dispute(db, user_id, "escrow_deal", deal.id, parties, statement[:5000])
        return (res or {}).get("id") or (res or {}).get("dispute_id")
    except ImportError:
        return None
    except Exception:
        log.exception("governance.open_dispute failed; using local dispute record")
        return None


def open_for_staff(db: Session, deal: EscrowDeal, statement: str) -> None:
    """Agora itself hands a deal to staff (a partial chargeback). `deal` is locked."""
    dispute_id = _open_local(db, deal, "system", statement, None)
    deal.dispute_id = dispute_id
    record(db, deal, None, "disputed", "disputed", dispute_id=dispute_id, via="local")
    tell(db, deal, ("buyer", "seller"), "escrow_disputed", "A deal needs a decision by Agora staff")


# --- the case --------------------------------------------------------------------------------------
def opened_event(db: Session, deal: EscrowDeal) -> Any:
    from .models import EscrowEvent

    return db.scalars(select(EscrowEvent).where(EscrowEvent.deal_id == deal.id, EscrowEvent.action == "disputed")
                      .order_by(EscrowEvent.created_at.desc()).limit(1)).first()


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def decide_by(db: Session, deal: EscrowDeal) -> datetime | None:
    ev = opened_event(db, deal)
    return _aware(ev.created_at) + timedelta(days=compliance.get_config().arbiter_days) if ev else None


def arbiter_decides(db: Session, deal: EscrowDeal, now: datetime | None = None) -> bool:
    """True while the decision belongs to the named arbiter alone: accepted, still a member, no tie to a side, in time."""
    from .arbiter import new_tie

    arb = (deal.meta or {}).get("arbiter") or {}
    if arb.get("status") != "accepted" or not person_ok(db, arb.get("user_id")) or new_tie(db, deal, arb["user_id"]):
        return False
    due = decide_by(db, deal)
    return due is None or (now or utcnow()) < due


def add_note(db: Session, deal_id: str, user_id: str, text: str, file_hashes: list[str] | None = None) -> None:
    deal, role = locked(db, deal_id, user_id)
    _expect(deal, "disputed")
    if not text.strip():
        raise BadRequest("write something first")
    mine = db.scalars(select(EscrowDisputeNote.id).where(EscrowDisputeNote.dispute_id == deal.dispute_id,
                                                         EscrowDisputeNote.role == role)).all()
    if len(mine) >= MAX_NOTES:
        raise Conflict("your side has added as much as a case can hold; use one file with everything")
    db.add(EscrowDisputeNote(deal_id=deal.id, dispute_id=str(deal.dispute_id), author_id=user_id, role=role,
                             text=text.strip()[:5000], file_hashes=clean_hashes(file_hashes)))
    record(db, deal, user_id, "dispute_note", None, dispute_id=deal.dispute_id, role=role)
    tell(db, deal, ("buyer", "seller", "arbiter"), "escrow_dispute_note", "Something was added to a dispute", but=user_id)


def notes(db: Session, deal: EscrowDeal, viewer_id: str | None = None) -> list[dict[str, Any]]:
    rows = db.scalars(select(EscrowDisputeNote).where(EscrowDisputeNote.dispute_id == (deal.dispute_id or ""),
                                                      EscrowDisputeNote.deal_id == deal.id)
                      .order_by(EscrowDisputeNote.created_at, EscrowDisputeNote.id))
    return [{"role": n.role, "text": n.text, "file_hashes": n.file_hashes or [], "yours": n.author_id == viewer_id,
             "at": _aware(n.created_at).isoformat()} for n in rows]


def withdraw_dispute(db: Session, deal_id: str, user_id: str) -> EscrowDeal:
    """Whoever opened a dispute may take it back while nobody decided it. The deal goes on where it stopped and every
    time limit moves by as long as the dispute stood open, so nothing is paid or refunded by surprise."""
    deal, role = locked(db, deal_id, user_id)
    _expect(deal, "disputed")
    ev = opened_event(db, deal)
    d = db.get(EscrowDispute, deal.dispute_id) if deal.dispute_id else None
    if d is None:
        raise Conflict("this dispute is with the group mediators; settle it there, or agree on a split here")
    if d.status != "open" or already_done(db, deal.id, f"resolution:{d.id}"):
        raise Conflict("this dispute is already decided")
    if d.opened_by == "system" or _side_of(db, deal, d) != role:
        raise Forbidden("only the side that opened the dispute can take it back")
    stood = int((utcnow() - _aware(ev.created_at)).total_seconds()) if ev else 0
    for ms in milestones(db, deal.id):
        key = {"pending": "deadline_extra_seconds", "delivered": "review_extra_seconds"}.get(ms.state)
        if key:
            ms.evidence = {**(ms.evidence or {}), key: int((ms.evidence or {}).get(key) or 0) + stood}
    d.status, deal.dispute_id = "withdrawn", None
    record(db, deal, user_id, "dispute_withdrawn", (ev.from_state if ev else None) or "in_progress", dispute_id=d.id)
    tell(db, deal, ("buyer", "seller", "arbiter"), "escrow_dispute_withdrawn", "A dispute was taken back", but=user_id)
    return deal


def _side_of(db: Session, deal: EscrowDeal, d: EscrowDispute) -> str | None:
    first = db.scalars(select(EscrowDisputeNote.role).where(EscrowDisputeNote.dispute_id == d.id)
                       .order_by(EscrowDisputeNote.created_at).limit(1)).first()
    return first or role_of(db, deal, d.opened_by)


def note_overdue(db: Session, now: datetime) -> None:
    """Job: tell everyone, once, when the arbiter did not decide in time (staff see it in their queue)."""
    for deal in db.scalars(select(EscrowDeal).where(EscrowDeal.state == "disputed").order_by(EscrowDeal.id)).all():
        arb = (deal.meta or {}).get("arbiter") or {}
        key = f"arbiter_overdue:{deal.dispute_id}"[:128]
        if arb.get("status") != "accepted" or already_done(db, deal.id, f"resolution:{deal.dispute_id}") \
                or already_done(db, deal.id, key) or arbiter_decides(db, deal, now):
            continue
        try:
            with db.begin_nested():  # another worker may be writing the same note
                record(db, deal, None, "arbiter_overdue", None, idem_key=key, dispute_id=deal.dispute_id)
        except IntegrityError:
            continue
        tell(db, deal, ("buyer", "seller", "arbiter"), "escrow_arbiter_overdue",
             "The arbiter has not decided in time: Agora staff can take over")


# --- mediator and decisions ------------------------------------------------------------------------
def assign_mediator(db: Session, dispute_id: str, mediator_id: str, moderator_id: str) -> EscrowDispute:
    from .arbiter import conflicts

    d = db.get(EscrowDispute, dispute_id)
    if d is None:
        raise NotFound("dispute not found")
    deal = payout.lock_deal(db, d.deal_id)
    db.refresh(d)
    if d.status != "open" or deal.dispute_id != d.id:
        raise Conflict(f"this dispute is already {d.status if d.status != 'open' else 'closed'}")
    if arbiter_decides(db, deal):
        raise Conflict("the arbiter both sides named decides this dispute; they still have time")
    if mediator_id in (deal.buyer_id, deal.seller_id) or role_of(db, deal, mediator_id) is not None:
        raise BadRequest("a party cannot mediate its own dispute")
    if not person_ok(db, mediator_id):
        raise BadRequest("the mediator must be an active member who is 18 or older")
    if d.mediator_id == mediator_id:
        return d  # already assigned: nothing to record twice
    ties = conflicts(db, deal, mediator_id)
    if ties:
        raise BadRequest("the mediator has a tie to one side: " + "; ".join(ties))
    d.mediator_id = mediator_id
    record(db, deal, moderator_id, "mediator_assigned", None, dispute_id=d.id, mediator_id=mediator_id)
    _notify(db, mediator_id, "escrow_mediator", "You were asked to decide a dispute about a deal", deal)
    return d


def claim_decision(db: Session, d: EscrowDispute, resolution: dict[str, Any]) -> None:
    """Exactly one decision per local dispute (conditional update; audit M11). The deal is locked."""
    res = db.execute(update(EscrowDispute).where(EscrowDispute.id == d.id, EscrowDispute.status == "open")
                     .values(status="resolved", resolution=resolution).execution_options(synchronize_session=False))
    db.refresh(d)
    if res.rowcount != 1:
        raise Conflict(f"this dispute is already {d.status}")


def resolve_local(db: Session, dispute_id: str, user_id: str, is_moderator: bool, buyer_bps: int,
                  seller_bps: int) -> dict:
    """Mediator/moderator decision on a local dispute. Only an OPEN dispute of a deal still in dispute can be
    resolved, exactly once. Staff decide a case with a named arbiter only when that arbiter cannot."""
    d = db.get(EscrowDispute, dispute_id)
    if d is None or not (is_moderator or user_id == d.mediator_id):
        if is_moderator:
            raise NotFound("dispute not found")
        raise Forbidden("only the assigned mediator or a moderator can resolve")  # the same for an unknown case
    try:
        deal = payout.lock_deal(db, dispute_id=d.id)
    except NotFound as exc:
        raise Conflict("this dispute has no deal in dispute") from exc
    if role_of(db, deal, user_id) is not None:
        raise Forbidden("you are part of this deal; a different staff member must decide it")
    db.refresh(d)
    if d.status != "open":
        raise Conflict(f"this dispute is already {d.status}")
    if deal.state != "disputed":
        raise Conflict(f"deal is {deal.state}; expected disputed")
    if arbiter_decides(db, deal):
        raise Conflict("the arbiter both sides named decides this dispute; they still have time")
    split = {"buyer_bps": buyer_bps, "seller_bps": seller_bps}
    if not divide.valid(split):
        raise BadRequest("buyer_bps + seller_bps must equal 10000")
    claim_decision(db, d, split)
    return apply_resolution(db, d.id, split, actor=user_id)


def parse_resolution(resolution: Any) -> dict[str, int] | None:
    """Accept {"buyer_bps","seller_bps"} as a dict or a JSON string; None when it carries no usable split."""
    if isinstance(resolution, str):
        try:
            resolution = json.loads(resolution)
        except ValueError:
            return None
    if not isinstance(resolution, dict) or "buyer_bps" not in resolution or "seller_bps" not in resolution:
        return None
    try:
        out = {"buyer_bps": int(resolution["buyer_bps"]), "seller_bps": int(resolution["seller_bps"])}
    except (TypeError, ValueError):
        return None
    return out if divide.valid(out) else None


def note_unsplit_resolution(db: Session, dispute_id: str, payload: dict[str, Any]) -> None:
    """Governance resolved (or gave up on) a dispute without a money split: a moderator must apply one."""
    deal = db.execute(select(EscrowDeal).where(EscrowDeal.dispute_id == dispute_id)).scalar_one_or_none()
    if deal is None or deal.state != "disputed":
        return
    record(db, deal, None, "resolution_needs_split", None, dispute_id=dispute_id,
           outcome=str(payload.get("outcome", ""))[:64], resolved=bool(payload.get("resolved", False)))


def apply_resolution(db: Session, dispute_id: str, resolution: dict[str, Any], actor: str | None = None) -> dict:
    """Split every unsettled milestone per the resolution, once per dispute (the deal row is locked and the
    `resolution:{dispute_id}` event is unique). Card refunds/transfers run after commit with server-only keys."""
    require_payments_open(db)
    deal = payout.lock_deal(db, dispute_id=dispute_id)
    if deal.state != "disputed" or already_done(db, deal.id, f"resolution:{dispute_id}"):
        return {"deal_id": deal.id, "state": deal.state, "outcome": deal.outcome}
    b, s = int(resolution.get("buyer_bps", 0)), int(resolution.get("seller_bps", 0))
    if b < 0 or s < 0 or b + s != money.BPS:
        raise BadRequest("buyer_bps + seller_bps must equal 10000")
    divide.divide(db, deal, b, s, f"resolve:{dispute_id}", "dispute", actor, {"dispute_id": dispute_id})
    record(db, deal, actor, "resolution_applied", None, idem_key=f"resolution:{dispute_id}", dispute_id=dispute_id,
           buyer_bps=b, seller_bps=s)
    deal.outcome = "refunded" if s == 0 else "split"
    tell(db, deal, ("buyer", "seller"), "escrow_decided", "A dispute was decided", but=actor)
    _maybe_finish(db, deal, actor)
    return {"deal_id": deal.id, "state": deal.state, "outcome": deal.outcome}


