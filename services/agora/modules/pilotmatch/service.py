"""Pilot Match: a tool maker's pilot, the labs' answers, check-ins, feedback. Matching is in matching.py, what each
side may read in reading.py, the daily job and staff counts in upkeep.py."""
from __future__ import annotations

import hashlib
import json
import logging
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core import events, groups, release
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import Group, User
from agora.core.notify import notify

from .matching import UNSEEN, _people_boost, aware, match, mod, shown_status  # noqa: F401 - used as service.*
from .models import PMCheckin, PMFeedback, PMInvite, PMOptIn, PMPilot

log = logging.getLogger("agora.pilotmatch")
NOT_ADVICE = "Pilot terms are an agreement between the maker and the lab. This is not legal advice."
CREATE_PER_DAY, OPEN_PER_DAY, CHECKINS_PER_DAY = 5, 20, 10
DAY = 86_400
EVALUATIONS = {"none": None, "score": "score", "neutral_ground": "neutralground"}  # how results are checked -> module
FIELDS = ("title", "tool_description", "field", "method", "requirements", "time_needed", "offers", "data_terms",
          "target_labs", "window_start", "window_end")


def _check(*texts: Any) -> None:
    for t in texts:
        if t:
            ok, reasons = mod().check_text(str(t))
            if not ok:
                from agora.modules.moderation.api import plain_reasons

                raise BadRequest("text not allowed: " + plain_reasons(reasons))


def _limit(db: Session, user_id: str, action: str, times: int, what: str) -> None:
    if not mod().allow_action(db, user_id, f"pilotmatch.{action}", times, DAY):
        raise HTTPException(status_code=429, detail=f"you have reached today's limit for {what}")


# ---- what is available on this server ------------------------------------------------------
def payment_available() -> bool:
    """Paying a lab needs the Deal card (escrow), which is off until payments are activated."""
    return release.is_running("escrow")


def options() -> dict[str, Any]:
    return {"payment_available": payment_available(),
            "evaluations": [k for k, m in EVALUATIONS.items() if m is None or release.is_running(m)]}


def _payment(offers: dict[str, Any] | None) -> int:
    return int((offers or {}).get("payment_minor", 0) or 0)


def _is_adult(db: Session, user_id: str) -> bool:
    u = db.get(User, user_id)
    return bool(u and u.adult_confirmed)


# ---- the maker's side ----------------------------------------------------------------------
def _clean(db: Session, maker_id: str, data: dict[str, Any]) -> dict[str, Any]:
    out = {k: data[k] for k in FIELDS if data.get(k) is not None}
    for k, v in out.items():
        if isinstance(v, str):
            out[k] = v.strip()
    if not out.get("title") or not out.get("tool_description"):
        raise BadRequest("a title and a description of the tool are needed")
    offers, terms = out.get("offers") or {}, out.get("data_terms") or {}
    _check(*(out.get(k) for k in ("title", "tool_description", "field", "method", "requirements", "time_needed")),
           offers.get("support"), terms.get("where_data_stays"))
    if _payment(offers) > 0:
        if not payment_available():
            raise BadRequest("payment to labs is not available yet")
        if not _is_adult(db, maker_id):
            raise Forbidden("paid pilots are for members 18 or older")
    if (terms.get("evaluation") or "none") not in options()["evaluations"]:
        raise BadRequest("that way of checking results is not available yet")
    start, end = aware(out.get("window_start")), aware(out.get("window_end"))
    if start and end and end < start:
        raise BadRequest("the end must be after the start")
    if end and end <= utcnow():
        raise BadRequest("the end date has already passed")
    return {**out, "window_start": start, "window_end": end}


def create_pilot(db: Session, maker_id: str, data: dict[str, Any]) -> PMPilot:
    clean = _clean(db, maker_id, data)
    _limit(db, maker_id, "create", CREATE_PER_DAY, "new pilots")
    p = PMPilot(maker_id=maker_id, **clean)
    db.add(p)
    db.flush()
    return p


def update_pilot(db: Session, pilot_id: str, user_id: str, data: dict[str, Any]) -> PMPilot:
    """Only a draft can change: labs answer the terms they were shown."""
    p = own_pilot(db, pilot_id, user_id, lock=True)
    if p.status != "draft":
        raise Conflict("only a draft can be edited")
    clean = _clean(db, user_id, data)
    for k in FIELDS:
        if k in clean:
            setattr(p, k, clean[k])
    db.flush()
    return p


def _get(db: Session, model: Any, row_id: str, lock: bool) -> Any:
    if not lock:
        return db.get(model, row_id)
    db.flush()
    return db.get(model, row_id, with_for_update=True, populate_existing=True)


def get_pilot(db: Session, pilot_id: str, lock: bool = False) -> PMPilot:
    p = _get(db, PMPilot, pilot_id, lock)
    if p is None:
        raise NotFound("pilot not found")
    return p


def own_pilot(db: Session, pilot_id: str, user_id: str, lock: bool = False) -> PMPilot:
    p = get_pilot(db, pilot_id, lock)
    if p.maker_id != user_id:
        raise NotFound("pilot not found")
    return p


def open_pilot(db: Session, pilot: PMPilot) -> list[PMInvite]:
    """Open a draft, or look for more labs for an open pilot."""
    if pilot.status == "closed":
        raise Conflict("pilot is closed")
    if pilot.window_end and aware(pilot.window_end) <= utcnow():
        raise Conflict("the end date has already passed")
    _limit(db, pilot.maker_id, "open", OPEN_PER_DAY, "lab searches")
    pilot.status = "open"
    db.flush()
    return match(db, pilot)


def close_pilot(db: Session, pilot: PMPilot) -> PMPilot:
    """No new labs. Unanswered invites end; labs already in keep their agreement, check-ins and feedback."""
    pilot.status = "closed"
    db.flush()
    # The condition is checked by the UPDATE itself, on the row as it is once a lab's answer has committed: an invite
    # accepted at the same moment is never overwritten.
    for was, then in (("invited", "expired"), ("withheld", "lapsed")):
        db.execute(update(PMInvite).where(PMInvite.pilot_id == pilot.id, PMInvite.status == was).values(status=then)
                   .execution_options(synchronize_session="fetch"))
    return pilot


# ---- the lab's side ------------------------------------------------------------------------
def set_optin(db: Session, user_id: str, group_id: str, enabled: bool, cap: int) -> PMOptIn:
    groups.require_group_admin(db, group_id, user_id)
    if not 0 <= cap <= 10:
        raise BadRequest("monthly_cap must be 0..10")
    q = select(PMOptIn).where(PMOptIn.group_id == group_id)
    row = db.execute(q).scalar_one_or_none()
    if row is None:
        try:
            with db.begin_nested():
                row = PMOptIn(group_id=group_id, set_by=user_id, enabled=enabled, monthly_cap=cap)
                db.add(row)
                db.flush()
        except IntegrityError:  # another admin saved it at the same moment
            row = db.execute(q).scalar_one()
    row.enabled, row.monthly_cap, row.set_by = enabled, cap, user_id
    db.flush()
    return row


def invite_for_member(db: Session, invite_id: str, user_id: str, admin: bool = False,
                      lock: bool = False) -> tuple[PMInvite, PMPilot]:
    """The invite as a current member of the lab. One the lab has not accepted disappears when its maker can no
    longer be reached (blocked, banned, gone); an accepted one stays: it is the lab's record."""
    inv = _get(db, PMInvite, invite_id, lock)
    if inv is None or inv.status in UNSEEN or groups.membership(db, inv.group_id, user_id) is None:
        raise NotFound("invite not found")
    p = get_pilot(db, inv.pilot_id)
    if inv.status not in ("accepted", "completed") and not mod().may_reach(db, user_id, p.maker_id):
        raise NotFound("invite not found")
    if admin:
        groups.require_group_admin(db, inv.group_id, user_id)
    return inv, p


def agreement_terms(p: PMPilot, g: Group) -> dict[str, Any]:
    terms = {"pilot_id": p.id, "title": p.title, "tool": p.tool_description, "requirements": p.requirements,
             "offers": p.offers, "data_terms": p.data_terms, "time_needed": p.time_needed,
             "window": [d.isoformat() if d else None for d in (aware(p.window_start), aware(p.window_end))],
             "lab_group_id": g.id, "lab_name": g.name, "statement": NOT_ADVICE}
    return {**terms, "sha256": hashlib.sha256(json.dumps(terms, sort_keys=True, default=str).encode()).hexdigest()}


def _make_deal(db: Session, inv: PMInvite, p: PMPilot, user_id: str) -> None:
    """A draft Deal card both sides must still sign: the maker pays (buyer), the admin who accepted is paid for the lab
    (seller). Without it the pilot goes ahead and says that no payment is set up."""
    if not payment_available():
        return
    if not _is_adult(db, user_id):
        raise Forbidden("paid pilots are for members 18 or older")
    from agora.modules.escrow import api as escrow

    try:
        with db.begin_nested():
            deal = escrow.create_deal(
                db, created_by=user_id, seller_id=user_id, buyer_id=p.maker_id, title=f"Pilot: {p.title}", purpose="other",
                milestones=[{"amount_minor": _payment(p.offers), "description": "pilot completed", "condition": "both_sign_off"}])
        inv.escrow_deal_id = deal["id"]
    except HTTPException as exc:
        log.warning("no deal card for a pilot: status %s", exc.status_code)


def accept(db: Session, user_id: str, invite_id: str, accept_terms: bool) -> PMInvite:
    inv, p = invite_for_member(db, invite_id, user_id, admin=True, lock=True)
    if not accept_terms:
        raise BadRequest("the terms must be accepted explicitly")
    if shown_status(inv) != "invited" or p.status != "open" or (p.window_end and aware(p.window_end) <= utcnow()):
        raise Conflict("invite is not open")
    g = groups.get_group(db, inv.group_id)
    if g.status != "open":
        raise Conflict("this group is archived")
    inv.status, inv.accepted_by = "accepted", user_id
    if _payment(p.offers) > 0:
        _make_deal(db, inv, p, user_id)
    inv.agreement = {**agreement_terms(p, g), "accepted_by": user_id, "accepted_at": utcnow().isoformat()}
    db.flush()
    _tell_maker(db, p, inv, "pilotmatch.accepted", "A lab accepted your pilot")
    events.publish(db, "pilotmatch.accepted", {"pilot_id": p.id, "invite_id": inv.id, "group_id": inv.group_id})
    return inv


def _tell_maker(db: Session, p: PMPilot, inv: PMInvite, kind: str, title: str) -> None:
    """The news comes from the lab. Who in it acted is never in the notice, and the notice never depends on it: a
    missing alert after blocking a suspect would name them too."""
    notify(db, p.maker_id, kind, title, "Open your pilot to see it.", {"invite_id": inv.id, "pilot_id": p.id})


def decline(db: Session, user_id: str, invite_id: str) -> PMInvite:
    inv, _ = invite_for_member(db, invite_id, user_id, admin=True, lock=True)
    if shown_status(inv) != "invited":
        raise Conflict("invite is not open")
    inv.status = "declined"
    db.flush()
    return inv


def checkin(db: Session, user_id: str, invite_id: str, status: str, hours: float, note: str) -> PMCheckin:
    inv, p = invite_for_member(db, invite_id, user_id, lock=True)  # not beside the maker's account being erased
    if inv.status != "accepted":
        raise Conflict("pilot not in progress")
    if status not in ("on_track", "blocked", "done"):
        raise BadRequest("status must be on_track, blocked or done")
    _check(note)
    _limit(db, user_id, "checkin", CHECKINS_PER_DAY, "check-ins")
    c = PMCheckin(invite_id=inv.id, author_id=user_id, status=status, hours_spent=max(0.0, hours), note=note.strip())
    db.add(c)
    db.flush()
    _tell_maker(db, p, inv, "pilotmatch.checkin", "A lab checked in on your pilot")
    return c


def submit_feedback(db: Session, user_id: str, invite_id: str, data: dict[str, Any]) -> PMFeedback:
    """The lab's verdict. It can be changed later, also to publish it or take it back."""
    inv, p = invite_for_member(db, invite_id, user_id, admin=True, lock=True)
    if inv.status not in ("accepted", "completed"):
        raise Conflict("pilot not in progress")
    if data["outcome"] not in ("worked", "partly", "did_not"):
        raise BadRequest("outcome must be worked, partly or did_not")
    _check(data.get("blockers"), data.get("comments"), data.get("verdict_text"))
    if data.get("publish_verdict") and not (data.get("verdict_text") or "").strip():
        raise BadRequest("a verdict text is needed to publish")
    fb = db.execute(select(PMFeedback).where(PMFeedback.invite_id == inv.id)).scalar_one_or_none()
    first = fb is None
    if fb is None:
        fb = PMFeedback(invite_id=inv.id, author_id=user_id, outcome=data["outcome"])
        db.add(fb)
    for k in ("outcome", "time_saved_hours", "blockers", "comments", "publish_verdict", "verdict_text"):
        if k in data:
            setattr(fb, k, data[k])
    inv.status = "completed"
    db.flush()
    if first:
        _tell_maker(db, p, inv, "pilotmatch.feedback", "A lab gave feedback on your pilot")
    return fb
