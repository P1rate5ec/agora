"""Blind Validation: an AI team asks a real lab to test its prediction; prediction and result stay sealed from each
other until both are in, then open together. This file: from the first draft to the signed protocol and the money.
The result, opening and publishing are in opening.py; leaving, deadlines and deletion in lifecycle.py.

Payment rule (stated everywhere): the lab is paid on VALID SUBMISSION of a result that follows the agreed protocol,
never on whether the prediction was right. Mechanically the escrow milestone's check is "the prediction seal is
released", which this module does only when a valid result arrives. A price of 0 is an unpaid study: no deal at all.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow

from .common import (
    PAYMENT_RULE,
    as_role,
    aware,
    clean,
    decode,
    emit,
    escrow_api,
    expect,
    get_study,
    limit,
    notify,
    paid_available,
    seal_api,
)
from .models import BvStudy
from .people import lab_conflicts as lab_conflicts  # noqa: PLC0414 - re-export
from .people import require_independent, require_known_lab

CURRENCIES = ("USD", "EUR", "GBP")
MAX_PRICE_MINOR = 100_000_000
DEFAULT_RESULT_DAYS = 60
MAX_RESULT_DAYS = 730
MIN_RESULT_HOURS = 1
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def check_deadline(when: datetime | None) -> datetime | None:
    when = aware(when)
    if when is None:
        return None
    now = utcnow()
    if when < now + timedelta(hours=MIN_RESULT_HOURS):
        raise BadRequest("the result deadline must be in the future")
    if when > now + timedelta(days=MAX_RESULT_DAYS):
        raise BadRequest("the result deadline can be at most two years away")
    return when


def create(db: Session, team_id: str, title: str, field: str, price_minor: int, currency: str = "USD",
           result_deadline: datetime | None = None, agree_publication: bool = False) -> BvStudy:
    if not 0 <= price_minor <= MAX_PRICE_MINOR:
        raise BadRequest("the price must be 0 (unpaid) or a positive amount up to 1,000,000")
    currency = currency.strip().upper()
    if currency not in CURRENCIES:
        raise BadRequest(f"currency must be one of {', '.join(CURRENCIES)}")
    if price_minor and not paid_available():
        raise Conflict("paid studies are not available on this server yet; set the price to 0 for an unpaid study")
    title, field = clean(title, "the title", 200), clean(field, "the field", 100, required=False)
    deadline = check_deadline(result_deadline)
    limit(db, team_id, "create", 20, 86400)
    s = BvStudy(team_id=team_id, title=title, field=field, price_minor=price_minor, currency=currency,
                result_deadline=deadline, team_terms_at=utcnow() if agree_publication else None)
    db.add(s)
    db.flush()
    emit(db, s, "created")
    return s


def seal_prediction(db: Session, study_id: str, team_id: str, payload_b64: str, custody: str = "agora",
                    commitment: str | None = None) -> BvStudy:
    """Seal (or, before any lab was asked, replace) the prediction. custody "team": `payload_b64` is ciphertext made in
    the browser and `commitment` binds the team to one plaintext (opening.py checks it)."""
    s = as_role(db, study_id, team_id, "team", "only the team seals the prediction")
    expect(s, "draft", "prediction_sealed")
    if custody not in ("agora", "team"):
        raise BadRequest("custody must be agora or team")
    if custody == "team" and not HEX64.match(commitment or ""):
        raise BadRequest("a prediction only the team can open needs its commitment (64 hex characters)")
    if s.past_lab_ids:
        raise Conflict("a lab was already invited, so the sealed prediction can no longer be replaced")
    seal = seal_api().seal_payload(db, team_id, decode(payload_b64), "blindvalidation_prediction",
                                   {"study_id": s.id, "custody": custody}, store_ciphertext=True,
                                   release_policy={"type": "all_of", "approvers": [team_id]})
    s.prediction_seal_id, s.state, s.custody = seal["seal_id"], "prediction_sealed", custody
    s.commitment, s.prediction_sealed_at = commitment if custody == "team" else None, utcnow()
    emit(db, s, "prediction_sealed")
    return s


def invite_lab(db: Session, study_id: str, team_id: str, lab_id: str) -> BvStudy:
    s = as_role(db, study_id, team_id, "team", "only the team invites a lab")
    expect(s, "prediction_sealed")
    if lab_id in (s.past_lab_ids or []):
        raise Conflict("this lab was already asked about this study")
    if lab_id != team_id:
        require_known_lab(db, lab_id)
    require_independent(db, team_id, lab_id)
    limit(db, team_id, "invite", 20, 86400)
    s.lab_id, s.state, s.invited_at = lab_id, "lab_invited", utcnow()
    s.past_lab_ids = [*(s.past_lab_ids or []), lab_id]
    db.flush()
    notify(db, lab_id, "Invitation to run a blind validation", s)
    emit(db, s, "lab_invited")
    return s


def lab_accept(db: Session, study_id: str, lab_id: str, agree_publication: bool = False) -> BvStudy:
    s = as_role(db, study_id, lab_id, "lab", "only the invited lab accepts")
    if s.state == "lab_accepted":
        return s
    expect(s, "lab_invited")
    require_independent(db, s.team_id, lab_id)  # a tie may have formed since the invitation
    s.state, s.lab_terms_at = "lab_accepted", utcnow() if agree_publication else None
    notify(db, s.team_id, "The lab accepted: send it the protocol", s)
    emit(db, s, "lab_accepted")
    return s


def seal_protocol(db: Session, study_id: str, team_id: str, payload_b64: str) -> BvStudy:
    s = as_role(db, study_id, team_id, "team", "only the team proposes the protocol")
    expect(s, "lab_accepted", "protocol_sealed")
    seal = seal_api().seal_payload(db, team_id, decode(payload_b64), "blindvalidation_protocol", {"study_id": s.id},
                                   store_ciphertext=True)
    s.protocol_seal_id, s.protocol_sha256, s.state = seal["seal_id"], seal["sha256"], "protocol_sealed"
    s.protocol_version, s.change_request = s.protocol_version + 1, ""
    notify(db, s.lab_id, "The protocol is ready for you to read", s)
    emit(db, s, "protocol_sealed")
    return s


def protocol_text(db: Session, study_id: str, user_id: str) -> bytes:
    """Both parties read the protocol (never the prediction)."""
    s = get_study(db, study_id, user_id)
    raw = seal_api().owner_payload(db, s.protocol_seal_id, s.team_id) if s.protocol_seal_id else None
    if raw is None:
        raise NotFound("no protocol yet" if s.protocol_seal_id is None else "the protocol is no longer available")
    return raw


def request_changes(db: Session, study_id: str, lab_id: str, note: str) -> BvStudy:
    s = as_role(db, study_id, lab_id, "lab", "only the lab asks for changes to the protocol")
    expect(s, "protocol_sealed")
    s.change_request, s.state = clean(note, "the request", 2000), "lab_accepted"
    notify(db, s.team_id, "The lab asked for changes to the protocol", s)
    emit(db, s, "protocol_changes_requested")
    return s


def set_deadline(db: Session, study_id: str, team_id: str, when: datetime) -> BvStudy:
    """Before the protocol is agreed: any future date. After: only later than now set, and only for an unpaid study
    (a paid study's date is part of the signed payment agreement)."""
    s = as_role(db, study_id, team_id, "team", "only the team sets the deadline")
    expect(s, "draft", "prediction_sealed", "lab_invited", "lab_accepted", "protocol_sealed", "protocol_agreed")
    new = check_deadline(when)
    if s.state == "protocol_agreed":
        if s.price_minor:
            raise Conflict("the date is part of the signed payment agreement and can no longer change")
        old = aware(s.result_deadline)
        if old and new and new <= old:
            raise BadRequest("once the protocol is agreed the deadline can only move later")
    s.result_deadline = new
    if s.state in ("lab_accepted", "protocol_sealed", "protocol_agreed", "lab_invited"):
        notify(db, s.lab_id, "The deadline for the result changed", s)
    return s


_ANY = object()


def agree_protocol(db: Session, study_id: str, lab_id: str, protocol_sha256: str | None = None,
                   seen_deadline: object = _ANY) -> BvStudy:
    """Lab agrees to the sealed protocol. Paid: the escrow deal (team pays lab) is created and the lab signs it.
    Unpaid: the experiment can start at once. `seen_deadline` is the date on the lab's screen: the team can still move
    it until the lab agrees, so a date that changed meanwhile is refused."""
    s = as_role(db, study_id, lab_id, "lab", "only the lab agrees the protocol")
    if protocol_sha256 is not None and protocol_sha256.lower() != s.protocol_sha256:
        raise Conflict("the team sent a newer protocol; read it before you agree")
    if s.state == "protocol_agreed":
        return s
    expect(s, "protocol_sealed")
    deadline = aware(s.result_deadline)
    if seen_deadline is not _ANY and deadline != seen_deadline:
        raise Conflict("the team changed the date for the result; reload the page and read it before you agree")
    if deadline is None:
        s.result_deadline = utcnow() + timedelta(days=DEFAULT_RESULT_DAYS)
    elif deadline < utcnow() + timedelta(hours=MIN_RESULT_HOURS):
        raise Conflict("the deadline for the result has passed; ask the team to set a later one first")
    if s.price_minor:
        _create_deal(db, s, lab_id)
    s.state = "protocol_agreed"
    db.flush()
    notify(db, s.team_id, "The lab agreed to the protocol" + (": fund the study to start it" if s.price_minor else ""), s)
    emit(db, s, "protocol_agreed")
    return s


def _create_deal(db: Session, s: BvStudy, lab_id: str) -> None:
    if not paid_available():
        raise Conflict("payments are switched off on this server, so a paid study cannot go ahead now")
    escrow = escrow_api()
    deadline = aware(s.result_deadline)
    assert deadline is not None
    card = {"deliverable": f"Result of the experiment run under protocol sha256 {s.protocol_sha256}",
            "check": {"kind": "valid_result_submitted", "rule": PAYMENT_RULE},
            "delivery_deadline": deadline.isoformat()}
    deal = escrow.create_deal(db, s.team_id, lab_id, f"Blind Validation: {s.title}",
                              [{"amount_minor": s.price_minor, "description": PAYMENT_RULE,
                                "condition": "seal_unsealed", "params": {"seal_id": s.prediction_seal_id}}],
                              buyer_id=s.team_id, purpose="replication_bounty", currency=s.currency, card=card)
    s.deal_id, s.milestone_id = deal["id"], deal["milestones"][0]["id"]
    escrow.propose(db, s.deal_id, s.team_id)
    escrow.sign(db, s.deal_id, lab_id)


def fund(db: Session, study_id: str, team_id: str) -> dict:
    s = as_role(db, study_id, team_id, "team", "only the team funds")
    expect(s, "protocol_agreed")
    if not s.price_minor or not s.deal_id:
        raise Conflict("this study is unpaid: there is nothing to fund")
    escrow = escrow_api()
    escrow.sign(db, s.deal_id, team_id)
    return escrow.fund(db, s.deal_id, team_id, idem_key=f"bv:{s.id}")
