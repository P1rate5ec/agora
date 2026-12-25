"""Leaving a study, deadlines, the periodic job, escrow events and account deletion. Every state has a way out."""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import String, cast, or_, select
from sqlalchemy.orm import Session

from agora.core.errors import Conflict
from agora.core.ids import utcnow

from .common import (
    as_role,
    aware,
    clean,
    deal_state,
    emit,
    escrow_api,
    expect,
    get_study,
    log,
    notify,
    paid_available,
)
from .models import ENDED, OPEN_STATES, BvStudy
from .opening import open_together, publish

INVITE_DAYS = 14
REMIND_BEFORE = timedelta(days=3)


def _clear_lab(s: BvStudy) -> None:
    s.lab_id, s.invited_at, s.lab_terms_at, s.state = None, None, None, "prediction_sealed"
    s.protocol_seal_id, s.protocol_sha256, s.change_request = None, None, ""


def lab_decline(db: Session, study_id: str, lab_id: str) -> None:
    s = as_role(db, study_id, lab_id, "lab", "only the invited lab declines")
    expect(s, "lab_invited")
    _clear_lab(s)
    notify(db, s.team_id, "The lab declined: you can ask another one", s)
    emit(db, s, "lab_declined")


def withdraw_invitation(db: Session, study_id: str, team_id: str) -> BvStudy:
    s = as_role(db, study_id, team_id, "team", "only the team withdraws the invitation")
    expect(s, "lab_invited")
    lab = s.lab_id
    _clear_lab(s)
    notify(db, lab, "The invitation to a blind validation was withdrawn", s)
    emit(db, s, "invitation_withdrawn")
    return s


def cancel(db: Session, study_id: str, team_id: str) -> BvStudy:
    """The team can stop until the experiment starts. After that only a deadline or the lab ends the study, so a team
    cannot bury an outcome it is afraid of."""
    s = as_role(db, study_id, team_id, "team", "only the team cancels the study")
    if s.state == "cancelled":
        return s
    expect(s, "draft", "prediction_sealed", "lab_invited", "lab_accepted", "protocol_sealed", "protocol_agreed")
    if s.state == "protocol_agreed" and (not s.price_minor or _funded(db, s)):
        raise Conflict("the experiment has started, so the team can no longer cancel; the study ends with the "
                       "result, when the lab withdraws, or when the deadline passes")
    _end(db, s, "cancelled")
    notify(db, s.lab_id, "The team cancelled the study", s)
    return s


def lab_withdraw(db: Session, study_id: str, lab_id: str, note: str) -> BvStudy | None:
    """Before the protocol is agreed the team keeps its sealed prediction and can ask another lab (returns None: the
    study is no longer the lab's). Afterwards the study ends and a funded payment goes back to the team."""
    s = as_role(db, study_id, lab_id, "lab", "only the lab withdraws")
    if s.state == "withdrawn":
        return s
    expect(s, "lab_accepted", "protocol_sealed", "protocol_agreed")
    if s.state != "protocol_agreed":
        _clear_lab(s)
        notify(db, s.team_id, "The lab withdrew: you can ask another one", s)
        emit(db, s, "lab_withdrew")
        return None
    s.ended_note = clean(note, "the reason", 1000)
    _end(db, s, "withdrawn")
    notify(db, s.team_id, "The lab withdrew from the study", s)
    return s


def _funded(db: Session, s: BvStudy) -> bool:
    d = deal_state(db, s)
    return bool(s.funded_at) if d is None else d["state"] not in ("draft", "proposed", "accepted", "cancelled")


def _end(db: Session, s: BvStudy, state: str) -> None:
    s.state, s.ended_at = state, utcnow()
    db.flush()
    _refund(db, s)
    emit(db, s, state)


def _refund(db: Session, s: BvStudy) -> None:
    """Send a funded payment back. When escrow cannot do it now the job tries again; the record says so meanwhile."""
    if not s.deal_id or s.result_at or not _funded(db, s):  # a handed-in result has earned the payment
        return
    s.payment_state = "refund_pending"
    if not paid_available():
        return
    try:
        with db.begin_nested():
            escrow_api().refund_milestone(db, s.deal_id, s.milestone_id, reason=f"study_{s.state}")
        s.payment_state = "refunded"
    except HTTPException as exc:
        log.warning("refund waits for study %s (%s)", s.id, exc.status_code)


# --- escrow events -----------------------------------------------------------------------------------
def on_deal_event(db: Session, deal_id: str, action: str) -> None:
    s = db.execute(select(BvStudy).where(BvStudy.deal_id == deal_id)).scalar_one_or_none()
    if s is None:
        return
    s = get_study(db, s.id, lock=True)
    if action == "funded" and s.funded_at is None:
        s.funded_at = utcnow()
        if s.state == "protocol_agreed":
            notify(db, s.lab_id, "The study is funded: you can start the experiment", s)
        elif s.state in ENDED:  # paid after the study had already ended: straight back
            _refund(db, s)
    elif action == "cancelled" and s.state == "protocol_agreed":
        _end(db, s, "cancelled")
        for uid in (s.team_id, s.lab_id):
            notify(db, uid, "The payment agreement was cancelled, so the study ended", s)


# --- time ----------------------------------------------------------------------------------------------
def advance_due(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Job: unanswered invitations, reminders, missed deadlines, late openings, publication, pending money."""
    from agora.jobs import each_item

    now = now or utcnow()
    done = {"invites": 0, "reminders": 0, "expired": 0, "opened": 0, "published": 0, "money": 0}
    q = select(BvStudy.id).where(or_(
        BvStudy.state.in_(("lab_invited", "protocol_agreed", "result_in")),
        (BvStudy.state == "opened") & BvStudy.published.is_(False) & (BvStudy.publish_at <= now),
        BvStudy.payment_state.in_(("pending", "refund_pending"))))
    for sid in list(db.execute(q).scalars()):
        with each_item(db, "blind validation study"):
            _advance(db, get_study(db, sid, lock=True), now, done)
    return done


def _advance(db: Session, s: BvStudy, now: datetime, done: dict[str, int]) -> None:
    deadline, invited, open_by, publish_at = (aware(x) for x in (s.result_deadline, s.invited_at, s.open_by, s.publish_at))
    if s.state == "lab_invited" and (invited is None or now >= invited + timedelta(days=INVITE_DAYS)):
        lab = s.lab_id
        _clear_lab(s)
        notify(db, s.team_id, "The lab did not answer in time: you can ask another one", s)
        notify(db, lab, "The invitation to a blind validation ran out", s)
        emit(db, s, "invitation_expired")
        done["invites"] += 1
    elif s.state == "protocol_agreed" and deadline:
        if s.price_minor and s.funded_at and not paid_available():
            return  # the lab cannot hand in while escrow is switched off: do not hold that against it
        if now >= deadline:
            _end(db, s, "expired")
            for uid in (s.team_id, s.lab_id):
                notify(db, uid, "The deadline passed without a result: the study ended", s)
            done["expired"] += 1
        elif now >= deadline - REMIND_BEFORE and s.reminded_for != deadline.isoformat():
            s.reminded_for = deadline.isoformat()
            notify(db, s.lab_id, "The result of a blind validation is due soon", s)
            done["reminders"] += 1
    elif s.state == "result_in" and open_by:
        if now >= open_by:
            open_together(db, s, withheld=True)
            done["opened"] += 1
        elif now >= open_by - REMIND_BEFORE and s.reminded_for != open_by.isoformat():
            s.reminded_for = open_by.isoformat()
            notify(db, s.team_id, "Open your prediction soon, or the record will say it was withheld", s)
            done["reminders"] += 1
    elif s.state == "opened" and not s.published and publish_at and now >= publish_at:
        publish(db, s)
        done["published"] += 1
    if s.payment_state in ("pending", "refund_pending"):
        done["money"] += _settle_money(db, s)


def _settle_money(db: Session, s: BvStudy) -> int:
    d = deal_state(db, s)
    if d is None:
        return 0
    if s.payment_state == "refund_pending":
        _refund(db, s)
        return int(s.payment_state == "refunded")
    if d["milestones"] and d["milestones"][0]["state"] in ("released", "releasing"):
        s.payment_state = "released"
        return 1
    return 0


# --- account deletion -----------------------------------------------------------------------------------
def delete_user_data(db: Session, user_id: str) -> None:
    """The seal module drops the member's sealed contents; here: end or free what they were part of, tell the other
    side, and remove their id and words. The other side's own result or prediction stays."""
    rows = db.execute(select(BvStudy).where(or_(BvStudy.team_id == user_id, BvStudy.lab_id == user_id))).scalars().all()
    for s in rows:
        s = get_study(db, s.id, lock=True)
        role = "team" if s.team_id == user_id else "lab"
        if role == "team":
            if s.state in OPEN_STATES:
                _end(db, s, "cancelled")
                notify(db, s.lab_id, "The study ended because the team's account was closed", s)
            s.title, s.field, s.team_id, s.opening_key = "[deleted]", "", "deleted", None
        elif s.state in ("lab_invited", "lab_accepted", "protocol_sealed"):
            _clear_lab(s)
            notify(db, s.team_id, "The lab is no longer available: you can ask another one", s)
        else:
            if s.state in ("protocol_agreed", "result_in"):  # an unopened result is erased with its author
                _end(db, s, "withdrawn")
                notify(db, s.team_id, "The study ended because the lab's account was closed", s)
            s.lab_id, s.change_request, s.ended_note = "deleted", "", ""
        s.readings = {k: v for k, v in (s.readings or {}).items() if k != role}
        _forget_lab(s, user_id)
    for s in db.execute(select(BvStudy).where(cast(BvStudy.past_lab_ids, String).contains(user_id))).scalars():
        _forget_lab(s, user_id)
    db.flush()


def _forget_lab(s: BvStudy, user_id: str) -> None:
    if user_id in (s.past_lab_ids or []):
        s.past_lab_ids = [x if x != user_id else "deleted" for x in s.past_lab_ids]
