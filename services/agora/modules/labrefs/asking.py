"""Asking about a lab, and saying yes or no when asked. The asker is never told how many people were asked, who
declined, or that nobody was asked."""
from __future__ import annotations

import secrets
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify

from . import evidence, pool, service
from .models import Affiliation, Inquiry, Invite, Lab, Thread
from .names import one_off
from .timing import aware, next_day

INQUIRY_DAYS = 30
THREAD_DAYS = 14
ASK_AGAIN_DAYS = 90
MIN_ACCOUNT_DAYS = 7
MAX_ASKED = 12
NOTICE = "You have a private update on Agora"  # a lock screen must not say what about


def tell(db: Session, user_id: str) -> None:
    """The one notification of this feature: it never says which side of it the member is on."""
    notify(db, user_id, "labrefs.update", NOTICE, "", {"link": "/references"})


def refusal(db: Session, user_id: str, lab: Lab) -> str:
    """Why this member cannot ask about this lab, or "". Only facts about the asker and the weekly published yes/no."""
    me = evidence.own_orcid(db, user_id)
    if pool.barred_ids(db, [user_id]):
        return "barred"
    linked = db.execute(select(Affiliation.id).where(Affiliation.lab_id == lab.id, Affiliation.user_id == user_id)).first()
    if linked or me == lab.pi_orcid or evidence.coauthored(db, user_id, lab):
        return "own_lab"
    user = db.get(User, user_id)
    if user is None or service.days_since(user.created_at) < MIN_ACCOUNT_DAYS:
        return "new_account"
    since = utcnow() - timedelta(days=ASK_AGAIN_DAYS)
    if db.execute(select(Inquiry.id).where(Inquiry.lab_id == lab.id, Inquiry.candidate_id == user_id,
                                           Inquiry.created_at > since)).first():
        return "asked_before"
    return "" if lab.pool_open else "not_open"


REFUSALS = {
    "barred": "This is not available for your account.",
    "own_lab": "You are connected to this lab, so you cannot ask its former members here.",
    "new_account": f"You can ask once your account is {MIN_ACCOUNT_DAYS} days old. This makes fake questions harder.",
    "asked_before": f"You have already asked about this lab. You can ask again after {ASK_AGAIN_DAYS} days.",
    "not_open": "Not enough former members can be asked yet to keep each of them anonymous.",
}


def availability(db: Session, user_id: str, lab_id: str) -> dict[str, Any]:
    why = refusal(db, user_id, service.get_lab(db, lab_id))
    return {"inquiry_allowed": not why, "reason": REFUSALS.get(why, "")}


def open_inquiry(db: Session, candidate_id: str, lab_id: str, understood: bool) -> Inquiry:
    lab = service.get_lab(db, lab_id)
    if not understood:
        raise BadRequest("Please confirm that you have read how this works.")
    if not service.rate_ok(db, candidate_id, "inquiry", 3):
        raise Conflict("You have asked about several labs today. Please try again tomorrow.")
    why = refusal(db, candidate_id, lab)
    if why:
        raise Conflict(REFUSALS[why])
    inq = Inquiry(lab_id=lab_id, candidate_id=candidate_id, alias=one_off(), expires_at=utcnow() + timedelta(days=INQUIRY_DAYS))
    db.add(inq)
    db.flush()
    asked = pool.to_ask(db, lab, candidate_id)  # fewer than the minimum right now: nobody, and the asker cannot tell
    for uid in secrets.SystemRandom().sample(asked, min(len(asked), MAX_ASKED)):
        db.add(Invite(inquiry_id=inq.id, member_id=uid))
        tell(db, uid)
    db.flush()
    events.publish(db, "labrefs.inquiry_opened", {})  # that it happened, nothing about whom
    return inq


def get_inquiry(db: Session, user_id: str, inquiry_id: str) -> Inquiry:
    inq = db.get(Inquiry, inquiry_id)
    if inq is None or inq.candidate_id != user_id:
        raise NotFound(service.NOT_FOUND)
    return inq


def is_running(inq: Inquiry) -> bool:
    return inq.status == "open" and aware(inq.expires_at) > utcnow()


def close_inquiry(db: Session, user_id: str, inquiry_id: str) -> None:
    inq = get_inquiry(db, user_id, inquiry_id)
    inq.status = "closed"
    db.execute(update(Thread).where(Thread.inquiry_id == inq.id).values(status="closed").execution_options(synchronize_session="fetch"))
    db.flush()


# ---------------------------------------------------------------- the people asked
def about_asker(db: Session, inq: Inquiry, lab: Lab) -> dict[str, Any]:
    """What the person asked may know. Agora can say what it checked, not that the asker is who they seem to be."""
    user = db.get(User, inq.candidate_id)
    domain = (user.email or "").rsplit("@", 1)[-1].lower() if user else ""
    d = lab.institution_domain
    return {"pen_name": inq.alias or "Someone", "orcid_confirmed": bool(evidence.own_orcid(db, inq.candidate_id)),
            "same_institution": bool(d) and (domain == d or domain.endswith("." + d))}


def inbox(db: Session, member_id: str) -> list[dict[str, Any]]:
    from agora.modules.moderation import api as mod

    rows = db.execute(select(Invite, Inquiry, Lab).join(Inquiry, Inquiry.id == Invite.inquiry_id).join(Lab, Lab.id == Inquiry.lab_id)
                      .where(Invite.member_id == member_id, Invite.status == "pending", Inquiry.status == "open",
                             Inquiry.expires_at > utcnow(), Lab.hidden.is_(False)).order_by(Invite.created_at.desc()).limit(50)).all()
    out = []
    for inv, inq, lab in rows:
        if not mod.may_reach(db, inq.candidate_id, member_id):
            continue
        asker = about_asker(db, inq, lab)
        out.append({"invite_id": inv.id, "lab": service.lab_view(lab), "candidate": asker, "status": inv.status,
                    "title": f"{asker['pen_name']} asks about {lab.name}", "answer_by": aware(inq.expires_at).date().isoformat()})
    return out


def respond_invite(db: Session, member_id: str, invite_id: str, accept: bool, understood: bool) -> dict[str, Any]:
    from agora.modules.moderation import api as mod

    inv = db.get(Invite, invite_id)
    inq = db.get(Inquiry, inv.inquiry_id) if inv is not None else None
    lab = db.get(Lab, inq.lab_id) if inq is not None else None
    if inv is None or inq is None or lab is None or lab.hidden or inv.member_id != member_id or not is_running(inq):
        raise NotFound(service.NOT_FOUND)
    if accept and not understood:
        raise BadRequest("Please confirm that you have read the advice on staying anonymous.")
    if accept and (pool.barred_ids(db, [member_id, inq.candidate_id]) or not mod.may_reach(db, inq.candidate_id, member_id)):
        raise NotFound(service.NOT_FOUND)
    taken = db.execute(update(Invite).where(Invite.id == invite_id, Invite.status == "pending")
                       .values(status="accepted" if accept else "declined").execution_options(synchronize_session="fetch"))
    if taken.rowcount != 1:  # answered already, perhaps in another tab a moment ago
        raise NotFound(service.NOT_FOUND)
    if not accept:
        return {"status": "declined"}
    release = next_day(utcnow())
    t = Thread(inquiry_id=inq.id, candidate_id=inq.candidate_id, member_id=member_id, candidate_pid=_pid(), member_pid=_pid(),
               candidate_persona=about_asker(db, inq, lab), member_persona={"pen_name": one_off()},
               release_at=release, expires_at=release + timedelta(days=THREAD_DAYS))
    db.add(t)
    db.flush()
    inv.thread_id = t.id
    db.flush()
    return {"status": "accepted", "thread_id": t.id}


def _pid() -> str:
    return "p_" + secrets.token_hex(8)
