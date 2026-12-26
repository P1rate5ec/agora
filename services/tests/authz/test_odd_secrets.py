"""A stranger may put any characters where a token or signature goes. The answer is the same plain refusal as for any wrong
one: `hmac.compare_digest` raises on text that is not ASCII, which made these a server error (and, for invite links, told
an existing link from an unknown one)."""
from __future__ import annotations

import pytest

from agora.core.crypto import same_secret
from tests.conftest import auth

ODD = "\u00e9" * 24


@pytest.fixture
def quiet(client):
    client._transport.raise_server_exceptions = False
    return client


def test_same_secret():
    assert same_secret("abc", "abc")
    for wrong in ("", None, "abd", "ab", ODD, "\ud800"):
        assert not same_secret(wrong, "abc")


def test_chat_webhook_token(quiet):
    assert quiet.post("/v1/bridge/zulip/events", json={"token": ODD, "message": {}}).status_code == 401
    r = quiet.post("/v1/bridge/zulip/events", content=b'{"token": "\\ud800", "message": {}}')
    assert r.status_code == 401


@pytest.mark.parametrize("path,header,value,status", [
    ("/v1/bridge/mastodon/events", "x-hub-signature", ODD, 401),
    ("/v1/payments/webhooks/fake", "x-fake-signature", ODD, 400),
    ("/v1/escrow/webhooks/card", "x-signature", ODD, 400),
])
def test_webhook_signatures(quiet, path, header, value, status):
    r = quiet.post(path, content=b"{}", headers={header.encode(): value.encode("latin-1")})
    assert r.status_code == status, r.text


def test_real_providers_signatures():
    from agora.modules.escrow import stripe_connect
    from agora.modules.payments.providers import stripe
    from agora.modules.payments.providers.base import WebhookError
    from agora.modules.payments.providers.btcpay import BTCPayProvider

    with pytest.raises(WebhookError):
        stripe.verify_signature("s", b"{}", f"t=1,v1={ODD}")
    with pytest.raises(ValueError):
        stripe_connect.verify_signature("s", b"{}", f"t=1,v1={ODD}")
    provider = BTCPayProvider.__new__(BTCPayProvider)
    provider.webhook_secret = "s"
    with pytest.raises(WebhookError):
        provider.parse_webhook(b"{}", {"btcpay-sig": ODD})


def test_unsubscribe_link(quiet, make_user):
    from agora.modules.notifications.mail import unsubscribe_token

    head = unsubscribe_token(make_user().id).split(".")[0]
    assert quiet.get("/v1/notifications/unsubscribe", params={"token": f"{head}.{ODD}"}).status_code < 500


def test_invite_link_says_the_same_for_a_real_and_an_unknown_link(quiet, db, make_user):
    from agora.core.groups import create_group

    owner, stranger = make_user(), make_user()
    g = create_group(db, "Lab", owner.id)
    db.commit()
    made = quiet.post(f"/v1/groups/{g.id}/links", json={}, headers=auth(owner))
    assert made.status_code in (200, 201), made.text
    link_id = made.json()["id"]
    answers = [quiet.get(f"/v1/groups/links/{i}.{ODD}", headers=auth(stranger)) for i in (link_id, "0" * 32)]
    assert [a.status_code for a in answers] == [404, 404]
    assert answers[0].json() == answers[1].json()


def test_pkce_challenge():
    from agora.modules.byoagent.oauth import _pkce_ok

    assert not _pkce_ok("v" * 50, ODD * 2)
