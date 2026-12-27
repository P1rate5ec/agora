"""The result, opening both sides together, and publication.

What the other side can learn before the opening: that something is sealed, and when. Never its size, hash, or
contents. When only the team holds the key to its prediction, the lab's result waits unopened (state result_in), so
the team cannot look at the result before it decides to open; when it does not open in time, the result opens anyway
and the record says that the prediction was withheld."""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
from datetime import timedelta

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow

from .common import (
    PAYMENT_RULE,
    UNPAID_RULE,
    as_role,
    aware,
    clean,
    decode,
    emit,
    escrow_api,
    expect,
    get_study,
    log,
    notify,
    role_of,
    seal_api,
)
from .models import BvStudy

OPEN_DAYS = 7
PUBLISH_DAYS = 14
READINGS = ("held", "did_not_hold", "unclear")
PREDICTION_AAD = b"agora-blindvalidation/v1|prediction"
COMMIT_DOMAIN = b"agora-vault/v2|commit|"  # same commitment as the vault (vault/README.md)


def open_prediction_bytes(ciphertext: bytes, key_b64: str, commitment: str) -> bytes:
    """Plaintext of a browser-encrypted prediction (12-byte IV || AES-256-GCM), checked against the commitment made at
    sealing time: AES-GCM alone does not stop one ciphertext from having two readings, the commitment does."""
    try:
        opening = base64.b64decode(key_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise BadRequest("that is not the opening key of this prediction") from exc
    if len(opening) != 64 or len(ciphertext) < 28:
        raise BadRequest("that is not the opening key of this prediction")
    try:
        plain = AESGCM(opening[:32]).decrypt(ciphertext[:12], ciphertext[12:], PREDICTION_AAD)
    except InvalidTag as exc:
        raise BadRequest("that is not the opening key of this prediction") from exc
    made = hmac.new(opening[32:], COMMIT_DOMAIN + plain, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(made, commitment):
        raise BadRequest("the opened prediction does not match what was sealed")
    return plain


def submit_result(db: Session, study_id: str, lab_id: str, payload_b64: str, protocol_sha256: str) -> BvStudy:
    """Lab submits its sealed result without having seen the prediction. A valid submission earns the payment (if
    any) whatever the result says."""
    s = as_role(db, study_id, lab_id, "lab", "only the lab submits the result")
    if s.state in ("opened", "result_in"):
        return s
    expect(s, "protocol_agreed")
    raw = decode(payload_b64)
    if protocol_sha256.lower() != s.protocol_sha256:
        raise BadRequest("the result must name the agreed protocol's sha256")
    deadline = aware(s.result_deadline)
    if deadline and utcnow() > deadline:
        raise Conflict("the result deadline has passed")
    escrow = None
    if s.price_minor:
        escrow = escrow_api()
        if escrow.deal_status(db, s.deal_id)["state"] not in ("funded", "in_progress"):
            raise Conflict("the study must be funded before the result is submitted")
    seal = seal_api().seal_payload(db, lab_id, raw, "blindvalidation_result", {"study_id": s.id},
                                   store_ciphertext=True, release_policy={"type": "all_of", "approvers": [lab_id]})
    s.result_seal_id, s.result_at = seal["seal_id"], utcnow()
    seal_api().approve_release(db, s.prediction_seal_id, s.team_id)  # the payment condition; content stays gated here
    if escrow is not None:
        escrow.deliver(db, s.deal_id, s.milestone_id, lab_id, [seal["sha256"]], s.result_seal_id, "sealed result")
        _pay(db, s)
    if s.custody == "team":
        s.state, s.open_by = "result_in", s.result_at + timedelta(days=OPEN_DAYS)
        db.flush()
        notify(db, s.team_id, "The lab's result is in: open your prediction to see it", s)
        emit(db, s, "result_in")
    else:
        open_together(db, s)
    return s


def _pay(db: Session, s: BvStudy) -> None:
    """Release the payment now if the payment partner allows it; a check still pending there must not stop the lab
    from submitting on time (escrow releases a passed check by itself later)."""
    try:
        with db.begin_nested():
            escrow_api().release_on_check(db, s.deal_id, s.milestone_id, None)
        s.payment_state = "released"
    except HTTPException as exc:
        log.warning("payment release waits for study %s (%s)", s.id, exc.status_code)
        s.payment_state = "pending"


def open_together(db: Session, s: BvStudy, withheld: bool = False) -> None:
    seal = seal_api()
    with db.begin_nested():
        seal.approve_release(db, s.prediction_seal_id, s.team_id)
        seal.approve_release(db, s.result_seal_id, s.lab_id)
        if not (seal.is_released(db, s.prediction_seal_id) and seal.is_released(db, s.result_seal_id)):
            raise RuntimeError("seals did not both release")
    s.opened_at, s.state, s.prediction_withheld = utcnow(), "opened", withheld
    if s.team_terms_at and s.lab_terms_at:
        s.publish_at = s.opened_at + timedelta(days=PUBLISH_DAYS)
    outcome = {"study_id": s.id, "prediction_seal_id": s.prediction_seal_id, "result_seal_id": s.result_seal_id,
               "protocol_sha256": s.protocol_sha256, "deal_id": s.deal_id, "opened_at": s.opened_at.isoformat(),
               "prediction_withheld": withheld, "commitment": s.commitment,
               "payment_rule": PAYMENT_RULE if s.price_minor else UNPAID_RULE}
    rec = seal.seal_payload(db, s.team_id, json.dumps(outcome, sort_keys=True).encode(), "blindvalidation_outcome",
                            {"study_id": s.id}, store_ciphertext=True)
    s.outcome_seal_id = rec["seal_id"]
    db.flush()
    text = ("The time to open the prediction ran out: the result is now open" if withheld
            else "Blind validation opened: prediction and result are both visible")
    for uid in (s.team_id, s.lab_id):
        notify(db, uid, text, s)
    emit(db, s, "opened")


def open_prediction(db: Session, study_id: str, team_id: str, key_b64: str) -> BvStudy:
    """The team opens a prediction only it could read. Too late (withheld) is still better than never."""
    s = as_role(db, study_id, team_id, "team", "only the team opens its prediction")
    if s.state == "opened" and (not s.prediction_withheld or (s.readings or {}).get("opened_late")):
        return s
    expect(s, "result_in", "opened")
    raw = seal_api().owner_payload(db, s.prediction_seal_id, team_id)
    if raw is None or not s.commitment:
        raise NotFound("the sealed prediction is no longer available")
    open_prediction_bytes(raw, key_b64, s.commitment)
    s.opening_key = key_b64
    if s.state == "result_in":
        open_together(db, s)
    else:  # `prediction_withheld` stays: it is what the sealed outcome says happened at the deadline
        s.readings = {**(s.readings or {}), "opened_late": True}
        notify(db, s.lab_id, "The team opened its prediction late", s)
    return s


def _prediction(db: Session, s: BvStudy) -> bytes | None:
    raw = seal_api().release_payload(db, s.prediction_seal_id)
    if s.custody != "team":
        return raw
    if raw is None or not s.opening_key or not s.commitment:
        return None
    return open_prediction_bytes(raw, s.opening_key, s.commitment)


def opened_payloads(db: Session, study_id: str, user_id: str) -> dict:
    s = get_study(db, study_id, user_id)
    if s.state != "opened":
        raise Conflict("nothing opens until both the prediction and the result are in")
    return _payloads(db, s)


def _payloads(db: Session, s: BvStudy) -> dict:
    def b64(raw: bytes | None) -> str | None:
        return base64.b64encode(raw).decode() if raw else None

    return {"prediction_b64": b64(_prediction(db, s)), "prediction_withheld": s.prediction_withheld,
            "result_b64": b64(seal_api().release_payload(db, s.result_seal_id))}


def set_reading(db: Session, study_id: str, user_id: str, reading: str, note: str) -> BvStudy:
    """Each side says in its own words whether the prediction held. Agora never decides that."""
    s = get_study(db, study_id, user_id, lock=True)
    expect(s, "opened")
    if reading not in READINGS:
        raise BadRequest(f"reading must be one of {', '.join(READINGS)}")
    role = role_of(s, user_id)
    s.readings = {**(s.readings or {}), role: {"reading": reading, "note": clean(note, "the note", 2000, False),
                                               "at": utcnow().isoformat()}}
    notify(db, s.lab_id if role == "team" else s.team_id, "The other side added its reading of the outcome", s)
    return s


def consent_publish(db: Session, study_id: str, user_id: str) -> BvStudy:
    """Agree to publish now. Both: published at once. Otherwise it is published on `publish_at`, by itself."""
    s = get_study(db, study_id, user_id, lock=True)
    expect(s, "opened")
    role = role_of(s, user_id)
    if s.published or (s.publish_consent or {}).get(role):
        return s
    s.publish_consent = {**(s.publish_consent or {}), role: True}
    if s.publish_consent.get("team") and s.publish_consent.get("lab"):
        publish(db, s)
    else:
        notify(db, s.lab_id if role == "team" else s.team_id, "The other side is ready to publish the outcome", s)
    return s


def publish(db: Session, s: BvStudy) -> None:
    if s.published:
        return
    s.published, s.published_at = True, utcnow()
    db.flush()
    for uid in (s.team_id, s.lab_id):
        notify(db, uid, "The outcome is published", s)
    emit(db, s, "published")
