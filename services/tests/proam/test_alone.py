"""Pro-Am as the only switched-on hidden feature: only credit that can be given may be promised."""
from __future__ import annotations

import pytest

from agora.core import release

from .helpers import body, new_request, post


@pytest.fixture(autouse=True)
def _only_proam(monkeypatch):
    monkeypatch.setenv("AGORA_FEATURES_ENABLED", "proam")
    release.reload()
    yield
    monkeypatch.undo()
    release.reload()


@pytest.mark.parametrize("credit", ["assists", "co_authorship", "paid"])
def test_credit_of_a_switched_off_feature_cannot_be_promised(client, make_user, credit):
    r = post(client, "/requests", make_user("Ann"), body(credit_type=credit, pay_amount_minor=500))
    assert r.status_code == 400 and "not available on Agora yet" in r.json()["detail"]


def test_a_plain_acknowledgement_works(client, make_user):
    assert new_request(client, make_user("Ann"))
