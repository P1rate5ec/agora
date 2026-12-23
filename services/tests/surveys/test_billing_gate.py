"""Paid posting is gated by the payments activation gate: while billing is off nothing is charged and nothing goes
live; the charge is posted exactly once; a refused ad is refunded exactly once."""
import pytest
from sqlalchemy import select

from agora.core import release
from agora.modules.payments.models import LedgerTransaction
from tests.conftest import auth
from tests.surveys.test_surveys import _draft, _fund, _old


@pytest.fixture
def payments_off(monkeypatch):
    monkeypatch.setenv("AGORA_FEATURES_ENABLED", "surveys")
    monkeypatch.delenv("AGORA_PAYMENTS_ACTIVATED", raising=False)
    release.reload()
    yield monkeypatch
    monkeypatch.undo()
    release.reload()


def _status(client, owner, sid):
    return client.get(f"/v1/surveys/{sid}", headers=auth(owner)).json()


def test_priced_survey_cannot_be_published_while_billing_is_off(client, db, make_user, payments_off):
    owner = _old(make_user, "owner")
    sid = _draft(client, owner)
    r = client.post(f"/v1/surveys/{sid}/publish", headers=auth(owner))
    assert r.status_code == 503 and r.json()["detail"] == "billing is not available yet", r.text
    s = _status(client, owner, sid)
    assert s["status"] == "draft" and s["paid"] is False
    assert db.execute(select(LedgerTransaction)).scalars().all() == []


def test_free_group_poll_still_works_while_billing_is_off(client, db, make_user, payments_off):
    from agora.core import groups as cg

    owner, other = _old(make_user, "owner"), _old(make_user, "m")
    g = cg.create_group(db, "Lab", owner.id, [other.id])
    db.commit()
    sid = _draft(client, owner, audience="group", group_id=g.id, targeting={})
    r = client.post(f"/v1/surveys/{sid}/publish", headers=auth(owner))
    assert r.status_code == 200 and r.json()["status"] == "live", r.text


def test_publish_charges_exactly_once(client, db, make_user):
    owner = _old(make_user, "owner")
    sid = _draft(client, owner)
    _fund(db, owner.id, 1500)
    assert client.post(f"/v1/surveys/{sid}/publish", headers=auth(owner)).status_code == 200
    assert client.post(f"/v1/surveys/{sid}/publish", headers=auth(owner)).status_code == 409  # not a draft any more
    db.expire_all()
    charges = db.execute(select(LedgerTransaction).where(LedgerTransaction.kind == "charge")).scalars().all()
    assert [c.amount_minor for c in charges] == [500]
    from agora.modules.payments import api as pay

    w = pay.get_or_create_wallet(db, "user", owner.id, "CAD")
    assert w["balance_minor"] == 1000


@pytest.mark.parametrize("bad", ["-500", "5.00", "free", "1e3"])
def test_a_broken_price_setting_refuses_instead_of_posting_free(client, db, make_user, monkeypatch, bad):
    monkeypatch.setenv("AGORA_SURVEYS_PRICE_MINOR", bad)
    owner = _old(make_user, "owner")
    sid = _draft(client, owner)
    _fund(db, owner.id)
    r = client.post(f"/v1/surveys/{sid}/publish", headers=auth(owner))
    assert r.status_code == 503, r.text
    assert _status(client, owner, sid)["status"] == "draft"


def test_minor_cannot_publish_a_paid_survey(client, db, make_user):
    teen = _old(make_user, "teen", adult_confirmed=False)
    r = client.post("/v1/surveys/x/publish", headers=auth(teen))
    assert r.status_code == 403
