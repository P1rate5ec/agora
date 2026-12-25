import base64
import hashlib

import pytest
from fastapi import HTTPException

from agora.core.groups import create_group
from agora.modules.blindvalidation import opening, service, views
from agora.modules.escrow import api as escrow
from agora.modules.escrow import compliance, providers
from agora.modules.seal import api as seal

PRED = base64.b64encode(b"compound X binds target Y with Kd < 10nM").decode()
PROTO = b"SPR assay, 3 replicates, buffer B"
RESULT = base64.b64encode(b"Kd = 85nM (no binding below 10nM)").decode()


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    providers.set_providers()
    compliance.set_config()
    monkeypatch.setenv("AGORA_FLAG_BLINDVALIDATION", "1")
    yield
    providers.set_providers()


def _funded(db, team, lab):
    s = service.create(db, team.id, "Binding test", "biochem", 200_000)
    service.seal_prediction(db, s.id, team.id, PRED)
    service.invite_lab(db, s.id, team.id, lab.id)
    service.lab_accept(db, s.id, lab.id)
    service.seal_protocol(db, s.id, team.id, base64.b64encode(PROTO).decode())
    service.agree_protocol(db, s.id, lab.id)
    service.fund(db, s.id, team.id)
    escrow.mark_funded(db, s.deal_id)
    return s


def test_full_flow_wrong_prediction_still_pays(db, make_user):
    team, lab = make_user(), make_user()
    s = _funded(db, team, lab)
    assert service.protocol_text(db, s.id, lab.id) == PROTO
    assert seal.release_payload(db, s.prediction_seal_id) is None  # lab cannot read the prediction
    with pytest.raises(HTTPException):
        opening.opened_payloads(db, s.id, lab.id)
    s = opening.submit_result(db, s.id, lab.id, RESULT, hashlib.sha256(PROTO).hexdigest())
    assert s.state == "opened"
    assert seal.is_released(db, s.prediction_seal_id) and seal.is_released(db, s.result_seal_id)
    out = opening.opened_payloads(db, s.id, team.id)
    assert base64.b64decode(out["result_b64"]).startswith(b"Kd = 85nM")
    # the prediction was wrong; the lab is paid anyway because the submission was valid
    from agora.core import sideeffects

    sideeffects.drain(db)  # provider payout runs after commit (audit C2)
    st = escrow.deal_status(db, s.deal_id)
    assert st["milestones"][0]["state"] == "released" and st["state"] == "closed"
    assert seal.get_seal(db, s.outcome_seal_id)["kind"] == "blindvalidation_outcome"
    assert "never on whether the prediction was right" in service.PAYMENT_RULE


def test_invalid_submissions_rejected(db, make_user):
    team, lab = make_user(), make_user()
    s = _funded(db, team, lab)
    with pytest.raises(HTTPException):
        opening.submit_result(db, s.id, lab.id, RESULT, "0" * 64)  # wrong protocol
    with pytest.raises(HTTPException):
        opening.submit_result(db, s.id, team.id, RESULT, s.protocol_sha256)  # not the lab
    assert escrow.deal_status(db, s.deal_id)["milestones"][0]["state"] == "pending"


def test_result_needs_funding(db, make_user):
    team, lab = make_user(), make_user()
    s = service.create(db, team.id, "t", "", 1000)
    service.seal_prediction(db, s.id, team.id, PRED)
    service.invite_lab(db, s.id, team.id, lab.id)
    service.lab_accept(db, s.id, lab.id)
    service.seal_protocol(db, s.id, team.id, base64.b64encode(PROTO).decode())
    service.agree_protocol(db, s.id, lab.id)
    with pytest.raises(HTTPException):
        opening.submit_result(db, s.id, lab.id, RESULT, s.protocol_sha256)


def test_lab_conflict_check(db, make_user):
    team, lab = make_user(), make_user()
    s = service.create(db, team.id, "t", "", 1000)
    service.seal_prediction(db, s.id, team.id, PRED)
    create_group(db, "same lab", team.id, member_ids=[lab.id])
    with pytest.raises(HTTPException):
        service.invite_lab(db, s.id, team.id, lab.id)
    with pytest.raises(HTTPException):
        service.invite_lab(db, s.id, team.id, team.id)


def test_publish_needs_both(db, make_user):
    team, lab = make_user(), make_user()
    s = _funded(db, team, lab)
    opening.submit_result(db, s.id, lab.id, RESULT, s.protocol_sha256)
    opening.consent_publish(db, s.id, team.id)
    with pytest.raises(HTTPException):
        views.public_record(db, s.id)
    opening.consent_publish(db, s.id, lab.id)
    assert views.public_record(db, s.id)["published"] is True
