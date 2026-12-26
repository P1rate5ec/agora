"""After a trigger: the challenge window, the agents' decision, and handing the key to the recipients."""
from __future__ import annotations

import base64
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow

from . import material, people
from .common import check_text, day_words, emit, locked, record, tell
from .material import Share
from .models import IwvBeneficiary, IwvDeposit, IwvHandover
from .service import back_to_active

REPORT_AGAIN = timedelta(days=14)


def open_trigger(db: Session, d: IwvDeposit, kind: str, by: str | None, evidence: str, now: datetime) -> None:
    """Start the challenge window and tell everyone who can stop it. Also drops a pending cancellation: what the
    recipients were promised cannot be cancelled while its release is being decided."""
    d.state = "release_pending"
    d.trigger = {"kind": kind, "by": by, "evidence": evidence[:2000], "at": now.isoformat()}
    d.challenge_until = now + timedelta(days=d.challenge_days)
    d.cancel_at = None
    material.clear_release(db, d)
    record(d, "trigger", by, kind=kind)
    keepers = people.keeper_ids(db, d)
    until = day_words(d.challenge_until)
    what = ("The arbiter reported a breach. Answer the arbiter" if kind == "breach"
            else f"If {'your group is' if d.group_id else 'you are'} still here, say so with one tap")
    sent = tell(db, d, keepers, "A release process started for your deposit", f"{d.title}: {what} before {until}.",
                kind="ifwevanish.release_started")
    d.warned_at = now if sent or not keepers else None
    d.notices = ["open"]
    others = [a.user_id for a in people.agents_of(db, d.id)] + [b.user_id for b in people.recipients_of(db, d)]
    tell(db, d, [*others, d.arbiter_id], "A release process started for a sealed deposit",
         f"{d.title}: the depositor has until {until} to answer.")
    emit(db, d, "release_pending")
    db.flush()


def _reported_lately(d: IwvDeposit, user_id: str) -> bool:
    since = utcnow() - REPORT_AGAIN
    return any(h.get("action") == "trigger" and h.get("by") == user_id and datetime.fromisoformat(h["at"]) > since
               for h in d.history or [])


def _declare(db: Session, d: IwvDeposit, user_id: str, kind: str, evidence: str) -> IwvDeposit:
    if not evidence.strip():
        raise BadRequest("say what you know, for example a registry notice or unanswered messages")
    check_text(evidence)
    if d.state in ("release_pending", "releasable"):
        raise Conflict("a release process is already open")
    if d.state != "active":
        raise Conflict(f"this deposit is {d.state}")
    if _reported_lately(d, user_id):
        raise Conflict("you reported this in the last 14 days and it was settled; wait before you report it again")
    open_trigger(db, d, kind, user_id, evidence.strip(), utcnow())
    return d


def declare_dissolution(db: Session, deposit_id: str, user_id: str, evidence: str) -> IwvDeposit:
    d = locked(db, deposit_id)
    people.require_role(db, d, user_id, ("agent", "beneficiary"),
                        "only a release agent or a recipient can report that the depositor is gone")
    return _declare(db, d, user_id, "dissolution", evidence)


def declare_breach(db: Session, deposit_id: str, user_id: str, evidence: str) -> IwvDeposit:
    d = locked(db, deposit_id)
    people.require_role(db, d, user_id, ("arbiter",), "only the named arbiter can report a breach")
    return _declare(db, d, user_id, "breach", evidence)


def answer_breach(db: Session, deposit_id: str, user_id: str, answer: str) -> IwvDeposit:
    """The depositor's side of a breach report: the arbiter and the release agents see it before they decide."""
    d = locked(db, deposit_id)
    people.require_company(db, d, user_id)
    if d.state not in ("release_pending", "releasable") or d.trigger.get("kind") != "breach":
        raise Conflict("there is no breach report to answer")
    if not answer.strip():
        raise BadRequest("write your answer")
    check_text(answer)
    d.trigger = {**d.trigger, "answer": answer.strip()[:2000], "answered_at": utcnow().isoformat()}
    record(d, "breach_answered", user_id)
    tell(db, d, [d.arbiter_id, *(a.user_id for a in people.agents_of(db, d.id))],
         "The depositor answered the breach report")
    db.flush()
    return d


def withdraw_breach(db: Session, deposit_id: str, user_id: str) -> IwvDeposit:
    d = locked(db, deposit_id)
    people.require_role(db, d, user_id, ("arbiter",), "only the arbiter can withdraw a breach report")
    if d.state not in ("release_pending", "releasable") or d.trigger.get("kind") != "breach":
        raise Conflict("there is no breach report to withdraw")
    back_to_active(db, d)
    record(d, "breach_withdrawn", user_id)
    tell(db, d, [*people.keeper_ids(db, d), *(a.user_id for a in people.agents_of(db, d.id)),
                 *(b.user_id for b in people.recipients_of(db, d))], "The breach report was withdrawn")
    emit(db, d, "challenge_upheld")
    db.flush()
    return d


# ---- the agents' decision -------------------------------------------------------------------------------------
def _agent_deciding(db: Session, deposit_id: str, agent_id: str) -> IwvDeposit:
    d = locked(db, deposit_id)
    people.require_role(db, d, agent_id, ("agent",), "only a release agent can do this")
    if d.state not in ("releasable", "released"):
        raise Conflict("agents decide only after a release process started and the waiting period ended")
    return d


def my_share(db: Session, deposit_id: str, agent_id: str) -> dict:
    """Threshold: my wrapped key piece and the recipients to pass it to. Held back until a release is due, so that
    agents who agree among themselves cannot rebuild the key early."""
    d = _agent_deciding(db, deposit_id, agent_id)
    if d.mode != "threshold":
        raise Conflict("Agora holds the key of this deposit: there is no key piece to pass on")
    a = people.agent_row(db, d.id, agent_id)
    given = {h.recipient_id: h for h in db.execute(select(IwvHandover).where(
        IwvHandover.deposit_id == d.id, IwvHandover.agent_id == agent_id)).scalars()}
    out = []
    for b in people.recipients_of(db, d):
        fp = people.current_fingerprint(db, b.user_id)
        key = material.vault().public_key(db, b.user_id) if fp else None
        h = given.get(b.user_id)
        enough = d.state == "released" and len(_pieces_ready(db, d, b.user_id)) >= d.k
        out.append({"user_id": b.user_id, "public_key": key, "fingerprint": fp or None,
                    "handed_over": bool(h and fp and h.key_fingerprint == fp), "enough": enough})
    return {"envelope": a.envelope if a else None, "share_ref": d.share_ref, "recipients": out,
            "key_changed": bool(a and people.current_fingerprint(db, agent_id) not in ("", a.key_fingerprint))}


def _pieces_ready(db: Session, d: IwvDeposit, recipient_id: str) -> list[IwvHandover]:
    fp = people.current_fingerprint(db, recipient_id)
    rows = db.execute(select(IwvHandover).where(IwvHandover.deposit_id == d.id,
                                                IwvHandover.recipient_id == recipient_id)
                      .order_by(IwvHandover.created_at)).scalars()
    return [h for h in rows if h.key_fingerprint == fp]


def approve_release(db: Session, deposit_id: str, agent_id: str, shares: list[Share] | None = None) -> IwvDeposit:
    """An agent agrees to the release. Threshold: by passing their key piece, wrapped again in their browser to each
    recipient they checked. The deposit is released once k agents did so (for the same recipient)."""
    d = _agent_deciding(db, deposit_id, agent_id)
    a = people.agent_row(db, d.id, agent_id)
    assert a is not None
    recipients = {b.user_id for b in people.recipients_of(db, d)}
    if not recipients:
        raise Conflict("nobody is named to receive this deposit")
    if d.mode == "threshold":
        _hand_over(db, d, agent_id, shares or [], recipients)
    elif d.state == "released":
        return d
    if a.approved_at is None:
        a.approved_at, a.accepted = utcnow(), True
        record(d, "agent_approved", agent_id)
    db.flush()
    if d.state == "releasable":
        _release_if_due(db, d, recipients, agent_id)
    return d


def _hand_over(db: Session, d: IwvDeposit, agent_id: str, shares: list[Share], recipients: set[str]) -> None:
    if not shares:
        raise BadRequest("pass your key piece on to at least one recipient")
    for s in shares:  # agent_id of a hand-over Share is the recipient it is wrapped to
        rid = s.agent_id
        if rid not in recipients:
            raise BadRequest("this person is not a recipient of the deposit")
        if s.fingerprint.lower() != people.current_fingerprint(db, rid):
            raise Conflict("the recipient's vault key changed: load the page again and compare the code once more")
        env = material.check_envelope(s.envelope)
        h = db.execute(select(IwvHandover).where(IwvHandover.deposit_id == d.id, IwvHandover.agent_id == agent_id,
                                                 IwvHandover.recipient_id == rid)).scalar_one_or_none()
        before = len(_pieces_ready(db, d, rid))
        if h is None:
            h = IwvHandover(deposit_id=d.id, agent_id=agent_id, recipient_id=rid)
            db.add(h)
        h.envelope, h.key_fingerprint = env, s.fingerprint.lower()
        db.flush()
        if d.state == "released" and before < d.k <= len(_pieces_ready(db, d, rid)):
            tell(db, d, [rid], "A sealed deposit is ready for you", kind="ifwevanish.released")


def _release_if_due(db: Session, d: IwvDeposit, recipients: set[str], by: str) -> None:
    if d.mode == "threshold":
        ready = {r for r in recipients if len(_pieces_ready(db, d, r)) >= d.k}
        if not ready:
            return
    else:
        if sum(1 for a in people.agents_of(db, d.id) if a.approved_at) < d.k:
            return
        if material.open_server_key(db, d, by) is None:
            raise Conflict("the sealed key could not be opened")
        ready = recipients
    d.state, d.released_at = "released", utcnow()
    record(d, "released", None)
    tell(db, d, ready, "A sealed deposit is ready for you", kind="ifwevanish.released")
    tell(db, d, recipients - ready, "A sealed deposit is being released",
         f"{d.title}: ask the release agents to pass their key pieces on to you too.", kind="ifwevanish.released")
    tell(db, d, [*people.keeper_ids(db, d), *(a.user_id for a in people.agents_of(db, d.id))],
         "The deposit was released to its recipients")
    emit(db, d, "released")
    db.flush()


def withdraw_approval(db: Session, deposit_id: str, agent_id: str) -> IwvDeposit:
    """An agent who learns more can take their approval back until the release has happened."""
    d = _agent_deciding(db, deposit_id, agent_id)
    if d.state == "released":
        raise Conflict("the deposit is already released")
    a = people.agent_row(db, d.id, agent_id)
    if a is not None and a.approved_at is not None:
        a.approved_at = None
        db.execute(delete(IwvHandover).where(IwvHandover.deposit_id == d.id, IwvHandover.agent_id == agent_id))
        record(d, "approval_withdrawn", agent_id)
        db.flush()
    return d


# ---- receiving ------------------------------------------------------------------------------------------------
def _receiving(db: Session, deposit_id: str, user_id: str) -> IwvDeposit:
    d = locked(db, deposit_id)
    if d.state != "released" or "beneficiary" not in people.roles_of(db, d, user_id):
        raise NotFound("nothing released to you")
    return d


def key_for(db: Session, deposit_id: str, user_id: str) -> dict:
    d = _receiving(db, deposit_id, user_id)
    out = {"mode": d.mode, "artifact_sha256": d.artifact_sha256, "ciphertext_location": d.ciphertext_location,
           "version": d.version, "k": d.k, "has_copy": material.has_copy(db, d.id)}
    if d.mode == "threshold":
        pieces = _pieces_ready(db, d, user_id)
        out |= {"share_ref": d.share_ref, "shares_ready": len(pieces),
                "shares": [h.envelope for h in pieces] if len(pieces) >= d.k else []}
        if len(pieces) < d.k:
            return out
    else:
        key = material.open_server_key(db, d, user_id)
        if key is None:
            raise Conflict("key not released")
        out["key_b64"] = base64.b64encode(key).decode()
    if not any(h.get("action") == "received" and h.get("by") == user_id for h in d.history or []):
        record(d, "received", user_id)
        db.flush()
    return out


def copy_for(db: Session, deposit_id: str, user_id: str) -> dict:
    d = _receiving(db, deposit_id, user_id)
    if not d.ciphertext:
        raise NotFound("Agora does not keep a copy of this deposit; use the address given with the key")
    return {"ciphertext_b64": d.ciphertext, "artifact_sha256": d.artifact_sha256}


def owner_key(db: Session, deposit_id: str, user_id: str) -> dict:
    """The key wrapped to the depositor's own vault key, to split it again for new release agents."""
    d = locked(db, deposit_id)
    people.require_company(db, d, user_id)
    if d.mode != "threshold" or (d.owner_envelope or {}).get("by") != user_id:
        raise NotFound("only the person who uploaded this version can split its key again; upload a new version instead")
    return {"envelope": d.owner_envelope["envelope"], "share_ref": d.share_ref}


# ---- people who go --------------------------------------------------------------------------------------------
def drop_agent(db: Session, d: IwvDeposit, user_id: str) -> None:
    a = people.agent_row(db, d.id, user_id)
    if a is not None:
        db.delete(a)
    if d.state != "released":  # after a release, pieces already passed on belong to the recipient
        db.execute(delete(IwvHandover).where(IwvHandover.deposit_id == d.id, IwvHandover.agent_id == user_id))
    db.flush()


def drop_recipient(db: Session, d: IwvDeposit, user_id: str) -> None:
    db.execute(delete(IwvBeneficiary).where(IwvBeneficiary.deposit_id == d.id, IwvBeneficiary.user_id == user_id))
    db.execute(delete(IwvHandover).where(IwvHandover.deposit_id == d.id, IwvHandover.recipient_id == user_id))
    db.flush()

