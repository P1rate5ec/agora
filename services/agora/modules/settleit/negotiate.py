"""Invitation, claims (hidden until both are in), test versions, signatures, withdrawal."""
from __future__ import annotations

import re
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import events, groups
from agora.core.errors import BadRequest, Conflict, Forbidden
from agora.core.ids import utcnow

from . import common as c
from .models import SIClaim, SIDispute, SITest

KEY_RE = re.compile(r"^[a-z0-9_]{1,40}$")
MAX_OUTCOMES = 6
MAX_OUTCOME_CHARS = 1000
MAX_OPEN_WITH_ONE_PERSON = 3
QUIET_DAYS_AFTER_DECLINE = 30


def _cannot_invite() -> BadRequest:
    # One answer for "no such person", agent, inactive, under 18 and blocked: nothing to probe.
    return BadRequest("you cannot invite that person")


def create(db: Session, creator: str, other_id: str, topic: str, source_kind: str, source_ref: str) -> SIDispute:
    from agora.modules.account import api as account
    from agora.modules.moderation import api as mod

    if other_id == creator:
        raise BadRequest("pick someone else")
    if not c.active_human(db, other_id) or not account.is_adult(db, other_id) or c.blocked(db, creator, other_id):
        raise _cannot_invite()
    topic = topic.strip()
    if len(topic) < 3:
        raise BadRequest("say what you disagree about")
    c.check_text(topic)
    if source_kind not in ("feed_thread", "group", "none"):
        raise BadRequest("source_kind must be feed_thread, group or none")
    if source_kind == "group":
        groups.require_member(db, source_ref, creator)
        if not groups.is_member(db, source_ref, other_id):
            raise BadRequest("the other party is not in that group")
    dup = db.execute(select(SIDispute.id).where(
        SIDispute.party_a_id == creator, SIDispute.party_b_id == other_id, SIDispute.topic == topic,
        SIDispute.status.in_(c.OPEN_STATES))).first()
    if dup:
        raise Conflict("you already have this disagreement open with them")
    between = select(func.count()).select_from(SIDispute).where(SIDispute.party_a_id == creator,
                                                                SIDispute.party_b_id == other_id)
    if db.scalar(between.where(SIDispute.status == "declined", SIDispute.updated_at >
                               utcnow() - timedelta(days=QUIET_DAYS_AFTER_DECLINE))):
        raise Conflict(f"they declined an invitation from you; you can invite them again {QUIET_DAYS_AFTER_DECLINE} days after that")
    if db.scalar(between.where(SIDispute.status.in_(c.OPEN_STATES))) >= MAX_OPEN_WITH_ONE_PERSON:
        raise Conflict(f"you already have {MAX_OPEN_WITH_ONE_PERSON} open with them; finish one first")
    if not mod.allow_action(db, creator, "settleit.invite", 10, 86400):
        raise Conflict("you have sent many invitations today; try again tomorrow")
    d = SIDispute(topic=topic, party_a_id=creator, party_b_id=other_id, source_kind=source_kind,
                  source_ref=source_ref[:200], status="invited")
    c.touch(d)
    db.add(d)
    db.flush()
    c.tell(db, d, other_id, "settleit.invite", "You were invited to settle a disagreement with a test")
    events.publish(db, "settleit.created", {"dispute_id": d.id})
    return d


def respond_invite(db: Session, d: SIDispute, user_id: str, accept: bool) -> SIDispute:
    if user_id != d.party_b_id:
        raise Forbidden("only the invited party answers an invitation")
    c.expect(d, "invited", msg="this invitation was already answered or has lapsed")
    if accept:
        c.require_live(db, d)
    d.status = "negotiating" if accept else "declined"
    c.touch(d)
    db.flush()
    c.tell(db, d, d.party_a_id, "settleit.answer",
           "Your Settle It invitation was " + ("accepted" if accept else "declined"))
    return d


def withdraw(db: Session, d: SIDispute, user_id: str) -> SIDispute:
    """Before a runner starts either side may walk away. Once the test is running both must agree, except when the
    two can no longer work together (block or closed account) or the run is overdue."""
    c.require_party(d, user_id)
    c.expect(d, *c.OPEN_STATES, msg="there is nothing to withdraw from")
    if d.status == "invited" and user_id != d.party_a_id:
        raise Conflict("decline the invitation instead")
    them = c.other(d, user_id)
    if d.status == "running" and not (c.frozen(db, d) or c.overdue(d) or d.cancel_requested_by == them):
        if d.cancel_requested_by == user_id:
            raise Conflict("you already asked to stop; the other side has to agree")
        d.cancel_requested_by = user_id
        db.flush()
        c.tell(db, d, them, "settleit.cancel_request", "The other side asks to stop the running test")
        return d
    runner = d.lab_user_id if d.status in ("lab_pending", "running") and not c.party_runs(d) else None
    d.status, d.deadline_at, d.cancel_requested_by = "withdrawn", None, None
    if not c.end_payment(db, d):
        d.escrow_note = "the runner was already paid for: settle that payment in the deals screen"
    db.flush()
    if not c.blocked(db, user_id, them):
        c.tell(db, d, them, "settleit.withdrawn", "A disagreement was withdrawn")
    c.tell(db, d, runner, "settleit.withdrawn", "A test you were asked to run was withdrawn")
    return d


def keep_running(db: Session, d: SIDispute, user_id: str) -> SIDispute:
    """Take back, or turn down, a request to stop a running test."""
    c.require_party(d, user_id)
    if d.status != "running" or not d.cancel_requested_by:
        raise Conflict("nobody asked to stop")
    asked, d.cancel_requested_by = d.cancel_requested_by, None
    db.flush()
    if asked != user_id:
        c.tell(db, d, asked, "settleit.cancel_declined", "The other side wants the test to continue")
    return d


def _void_signatures(db: Session, d: SIDispute, by: str) -> None:
    t = c.test_of(db, d.id, d.current_version) if d.current_version else None
    if t and t.signed_by:
        t.signed_by = []
        c.tell(db, d, c.other(d, by), "settleit.signatures_void", "A claim changed: signatures were cleared")


def set_claim(db: Session, d: SIDispute, user_id: str, data: dict[str, str]) -> SIClaim:
    c.require_party(d, user_id)
    c.expect(d, "negotiating", msg="claims can only be edited before the test is signed by both")
    c.require_live(db, d)
    c.check_text(*data.values())
    shown = c.both_submitted(db, d)
    claim = c.claim_of(db, d.id, user_id) or SIClaim(dispute_id=d.id, user_id=user_id, claim="",
                                                     would_change_mind="", prediction="")
    was_complete = c.complete(claim)
    changed = any(getattr(claim, k) != v.strip() for k, v in data.items())
    for k, v in data.items():
        setattr(claim, k, v.strip())
    if shown and not c.complete(claim):
        raise BadRequest("a shown claim cannot be emptied; change it instead")
    if changed and shown:
        claim.revised = True
        _void_signatures(db, d, user_id)
    db.add(claim)
    c.touch(d)
    db.flush()
    if not was_complete and c.complete(claim):
        title = ("Both claims are in and visible" if c.both_submitted(db, d)
                 else "The other side submitted their claim; yours stays hidden from them until you submit")
        c.tell(db, d, c.other(d, user_id), "settleit.claim_submitted", title)
    return claim


def propose_test(db: Session, d: SIDispute, user_id: str, protocol: str, success: dict[str, str],
                 inconclusive: str) -> SITest:
    c.require_party(d, user_id)
    c.expect(d, "negotiating", msg="a test is already sealed or the dispute is not open")
    c.require_live(db, d)
    if not c.both_submitted(db, d):
        raise BadRequest("both parties must first state their claim, what would change their mind, and their prediction")
    keys = [k for k in success if k != "inconclusive"]
    if len(keys) < 2 or any(not str(success[k]).strip() for k in keys):
        raise BadRequest("success_criteria needs at least two outcomes, each with a description")
    if len(keys) > MAX_OUTCOMES or any(not KEY_RE.match(k) or len(success[k]) > MAX_OUTCOME_CHARS for k in keys):
        raise BadRequest(f"at most {MAX_OUTCOMES} outcomes, short lower-case keys, {MAX_OUTCOME_CHARS} characters each")
    if len({success[k].strip().lower() for k in keys}) != len(keys):
        raise BadRequest("two outcomes say the same thing")
    if len(protocol.strip()) < 10 or len(inconclusive.strip()) < 3:
        raise BadRequest("describe how the test runs and what would count as inconclusive")
    c.check_text(protocol, inconclusive, *(success[k] for k in keys))
    d.current_version += 1
    t = SITest(dispute_id=d.id, version=d.current_version, proposed_by=user_id, protocol=protocol.strip(),
               success_criteria={**{k: success[k].strip() for k in keys}, "inconclusive": inconclusive.strip()},
               inconclusive_criteria=inconclusive.strip(), signed_by=[])
    db.add(t)
    c.touch(d)
    db.flush()
    c.tell(db, d, c.other(d, user_id), "settleit.test_proposed", "A test was proposed", version=t.version)
    return t


def _agreement(db: Session, d: SIDispute, t: SITest) -> str:
    """Fingerprint of everything a signature covers: the test and both claims."""
    claims = {uid: {"claim": x.claim, "would_change_mind": x.would_change_mind, "prediction": x.prediction}
              for uid in c.parties(d) if (x := c.claim_of(db, d.id, uid))}
    return c.sha({"dispute_id": d.id, "topic": d.topic, "version": t.version, "protocol": t.protocol,
                  "success_criteria": t.success_criteria, "claims": claims, "parties": list(c.parties(d))})


def agreement(db: Session, d: SIDispute, t: SITest) -> str | None:
    """What to send back when signing, so nobody signs words that changed after they read them. None until both
    claims are shown (a fingerprint of a hidden claim would let the other side test guesses)."""
    return _agreement(db, d, t) if c.both_submitted(db, d) else None


def sign(db: Session, d: SIDispute, user_id: str, version: int, seen: str | None = None) -> SIDispute:
    c.require_party(d, user_id)
    if d.status == "sealed" and version == d.sealed_version:
        return d  # a repeated click after the second signature
    c.expect(d, "negotiating", msg="nothing to sign")
    c.require_live(db, d)
    if version != d.current_version or not version:
        raise Conflict("that is not the current version; read the latest one")
    t = c.test_of(db, d.id, version)
    assert t is not None
    if not c.both_submitted(db, d):
        raise Conflict("both claims must be complete before signing")
    if seen is not None and seen != _agreement(db, d, t):
        raise Conflict("a claim changed after you opened this; read it again before you sign")
    newly = user_id not in t.signed_by
    if newly:
        t.signed_by = [*t.signed_by, user_id]
    c.touch(d)
    if set(t.signed_by) >= set(c.parties(d)):
        seal(db, d, t)
    elif newly:
        c.tell(db, d, c.other(d, user_id), "settleit.signed", "The other side signed; the test waits for you")
    db.flush()
    return d


def unsign(db: Session, d: SIDispute, user_id: str) -> SIDispute:
    c.require_party(d, user_id)
    c.expect(d, "negotiating", msg="a sealed test cannot be unsigned")
    t = c.test_of(db, d.id, d.current_version) if d.current_version else None
    if not t or user_id not in t.signed_by:
        raise Conflict("you have not signed this version")
    t.signed_by = [u for u in t.signed_by if u != user_id]
    db.flush()
    return d


def seal(db: Session, d: SIDispute, t: SITest) -> None:
    d.seal_sha256 = _agreement(db, d, t)
    try:
        from agora.modules.seal import api as seal_api

        d.seal_id = seal_api.seal_hash(db, d.party_a_id, d.seal_sha256, "settleit_test", {"dispute_id": d.id})["seal_id"]
    except Exception:  # noqa: BLE001 - seal module off: the fingerprint is still recorded
        d.seal_id = None
    d.sealed_version, d.status = t.version, "sealed"
    c.touch(d)
    for uid in c.parties(d):
        c.tell(db, d, uid, "settleit.sealed", "The agreed test is sealed; no changes now")
    events.publish(db, "settleit.sealed", {"dispute_id": d.id, "sha256": d.seal_sha256})
