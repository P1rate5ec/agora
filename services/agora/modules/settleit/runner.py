"""Who runs the sealed test: one of the two, or a conflict-checked third person (optional fee through escrow)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from agora.core import release
from agora.core.errors import BadRequest, Conflict, NotFound

from . import circle
from . import common as c
from .models import SIDispute


def _tie(db: Session, lab_id: str, who: str, label: str) -> str | None:
    """One tie between a would-be runner and one party, or None."""
    if c.blocked(db, lab_id, who):
        return f"block between lab and {label}"
    how = circle.knows(db, who, lab_id)
    if how:
        return f"connected to {label}" if how == "connected" else f"shares a group with {label}"
    return hard_tie(db, lab_id, who, label)


def hard_tie(db: Session, lab_id: str, who: str, label: str) -> str | None:
    """A tie that rules a person out even when both sides would accept them: a block, or a paper written together."""
    if c.blocked(db, lab_id, who):
        return f"block between lab and {label}"
    # words the reason for members who opted out; fails closed
    from agora.modules.matching import api as matching

    return matching.coauthor_conflict(db, lab_id, [who], label)


def eligible(db: Session, lab_id: str) -> bool:
    from agora.modules.account import api as account

    return c.active_human(db, lab_id) and account.is_adult(db, lab_id)


def conflicts(db: Session, lab_id: str, a: str, b: str, known_to: tuple[str, ...] = ()) -> list[str]:
    """`known_to`: those who said openly that they know this person (circle.py)."""
    if not eligible(db, lab_id):
        return ["not an active human"]
    reasons = []
    for who, label in ((a, "party A"), (b, "party B")):
        if lab_id == who:
            reasons.append(f"is {label}")
        elif tie := (hard_tie if who in known_to else _tie)(db, lab_id, who, label):
            reasons.append(tie)
    return reasons


def _refusal(db: Session, d: SIDispute, lab_id: str, asker: str) -> str | None:
    """What the person proposing may be told: their own ties in detail, the other side's ties (which are private:
    blocks, connections, groups) only as "not independent"."""
    if not eligible(db, lab_id):
        return "that person cannot run a test"
    mine = _tie(db, lab_id, asker, "you")
    if mine and not mine.startswith("block"):
        return f"conflict of interest: {mine}"
    if mine or _tie(db, lab_id, c.other(d, asker), "the other side"):
        return "conflict of interest: that person could not be confirmed as independent"
    return None


def candidates(db: Session, d: SIDispute, asker: str, q: str = "", limit: int = 10) -> list[dict[str, Any]]:
    t = c.test_of(db, d.id, d.sealed_version or d.current_version or 0)
    text = q.strip() or f"{d.topic} {t.protocol if t else ''}"
    try:
        from agora.modules.matching import api as matching

        found = matching.search_people(db, text, exclude_user_ids=list(c.parties(d)), limit=limit * 3, viewer_id=asker)
    except TypeError:  # an older signature without viewer_id
        from agora.modules.matching import api as matching

        found = matching.search_people(db, text, exclude_user_ids=list(c.parties(d)), limit=limit * 3)
    except Exception:  # noqa: BLE001
        found = []
    out: list[dict[str, Any]] = []
    for hit in found:
        if not conflicts(db, hit["user_id"], *c.parties(d)):
            out.append({"user_id": hit["user_id"], "score": hit.get("score"), "why": hit.get("why", "")})
        if len(out) >= limit:
            break
    from agora.modules.profile import api as profile

    names = profile.visible_names(db, [x["user_id"] for x in out], asker)
    return [{**x, "display_name": names.get(x["user_id"], "")} for x in out]


def propose(db: Session, d: SIDispute, user_id: str, lab_id: str, fee: dict[str, Any] | None,
            from_circle: bool = False) -> SIDispute:
    c.require_party(d, user_id)
    c.expect(d, "sealed", msg="seal the agreed test first, and only one runner at a time")
    c.require_live(db, d)
    if d.lab_user_id and d.lab_user_id != lab_id:
        raise Conflict("someone is already proposed; either of you can turn them down first")
    by_party = c.is_party(d, lab_id)
    if fee:
        if by_party:
            raise BadRequest("no fee when one of you runs the test")
        if not release.is_running("escrow"):
            raise BadRequest("paid tests are not available yet; propose without a fee")
        from agora.modules.escrow import api as escrow

        limits, currency = escrow.card_limits(), str(fee.get("currency", "USD")).upper()
        if currency not in limits["currencies"] or not 0 < int(fee["amount_minor"]) <= limits["max_deal_minor"]:
            raise BadRequest(f"the fee must be above zero, at most {limits['max_deal_minor'] // 100:,}.00, in "
                             + " or ".join(limits["currencies"]))
    if d.lab_user_id == lab_id and circle.invited(d) and not by_party:
        why = None  # proposed already: this is an answer to it, checked in `approve`
    elif from_circle and not by_party:
        why = circle.refusal(db, lab_id, user_id)
    else:
        why = None if by_party else _refusal(db, d, lab_id, user_id)
    if why:
        raise Conflict(why)
    if d.lab_user_id == lab_id:
        if fee and (int(fee["amount_minor"]), str(fee.get("currency", "USD")).upper()) != (d.fee_minor, d.fee_currency):
            raise Conflict("this runner is already proposed with other terms; turn it down first")
        return approve(db, d, user_id, from_circle)
    d.lab_user_id, d.lab_proposed_by, d.lab_approved_by = lab_id, user_id, [user_id]
    d.lab_known_by = [c.slot(d, user_id)] if from_circle and not by_party else []
    if fee:
        d.fee_minor, d.fee_currency = int(fee["amount_minor"]), str(fee.get("currency", "USD")).upper()
    c.touch(d)
    db.flush()
    c.tell(db, d, c.other(d, user_id), "settleit.runner_proposed", "Someone they know was proposed to run the test" if circle.invited(d) else "Someone was proposed to run the test")
    return d


def approve(db: Session, d: SIDispute, user_id: str, know_them: bool = False) -> SIDispute:
    c.require_party(d, user_id)
    if d.status == "lab_pending" or (d.status == "running" and c.party_runs(d)):
        return d  # repeated click
    if d.status != "sealed" or not d.lab_user_id:
        raise Conflict("nobody is proposed to run it")
    c.require_live(db, d)
    circle.check_approval(db, d, user_id, know_them)
    d.lab_approved_by = sorted({*d.lab_approved_by, user_id})
    if set(d.lab_approved_by) >= set(c.parties(d)):
        if c.party_runs(d):
            d.status, d.lab_accepted = "running", True
            for uid in c.parties(d):
                c.tell(db, d, uid, "settleit.running", "You both agreed who runs the test")
        else:
            d.status = "lab_pending"
            c.tell(db, d, d.lab_user_id, "settleit.lab_request", "You are asked to run a neutral test")
        c.touch(d)
    db.flush()
    return d


def reject(db: Session, d: SIDispute, user_id: str) -> SIDispute:
    """Turn down (or take back) the proposed runner before they start; after an overdue run, release them."""
    c.require_party(d, user_id)
    if not d.lab_user_id or not (d.status in ("sealed", "lab_pending") or c.overdue(d)):
        raise Conflict("there is no runner to turn down")
    was, asked = d.lab_user_id, d.status != "sealed"
    c.clear_runner(db, d)
    db.flush()
    if asked and was not in c.parties(d):
        c.tell(db, d, was, "settleit.runner_released", "You are no longer asked to run a test")
    c.tell(db, d, c.other(d, user_id), "settleit.runner_rejected", "The proposed runner was turned down")
    return d


def answer(db: Session, d: SIDispute, user_id: str, accept: bool) -> SIDispute:
    if user_id != d.lab_user_id or d.status != "lab_pending":
        raise NotFound("dispute not found")
    if not accept:
        c.clear_runner(db, d)
        db.flush()
        for uid in c.parties(d):
            c.tell(db, d, uid, "settleit.lab_declined", "The proposed runner declined; choose someone else")
        return d
    c.require_live(db, d)
    said = tuple(u for u in c.parties(d) if c.slot(d, u) in d.lab_known_by)
    if conflicts(db, user_id, *c.parties(d), said):
        raise Conflict("a tie with one of the two has appeared since you were asked; please decline")
    d.lab_accepted, d.status = True, "running"
    c.touch(d)
    if d.fee_minor:
        _open_escrow(db, d)
    for uid in c.parties(d):
        c.tell(db, d, uid, "settleit.lab_accepted", "The person running your test accepted")
    db.flush()
    return d


def step_down(db: Session, d: SIDispute, user_id: str) -> None:
    """A third-party runner who took the job can give it back; the two choose again."""
    if user_id != d.lab_user_id or d.status != "running" or c.party_runs(d):
        raise NotFound("dispute not found")
    c.clear_runner(db, d)
    db.flush()
    for uid in c.parties(d):
        c.tell(db, d, uid, "settleit.lab_declined", "The person running your test stepped down")


def _open_escrow(db: Session, d: SIDispute) -> None:
    """Optional payment: the party who proposed the runner pays. A draft deal only; Agora never holds funds."""
    try:
        from agora.modules.escrow import api as escrow

        with db.begin_nested():  # a refused deal must not undo that the runner accepted
            deal = escrow.create_deal(
                db, d.lab_proposed_by or d.party_a_id, d.lab_user_id or "", f"Settle It: {d.topic}"[:200],
                [{"amount_minor": d.fee_minor, "description": "Run the sealed test and submit the sealed result",
                  "condition": "both_sign_off"}],
                buyer_id=d.lab_proposed_by, purpose="other", currency=d.fee_currency or "USD")
        d.escrow_deal_id, d.escrow_note = deal["id"], "draft payment created; it is agreed and paid in the deals screen"
    except Exception as exc:  # noqa: BLE001 - the test goes on without the payment
        d.escrow_note = f"payment not set up: {getattr(exc, 'detail', type(exc).__name__)}"[:300]
