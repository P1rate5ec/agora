"""Odd but well-formed JSON gets a plain refusal on every route, never a server error."""
from __future__ import annotations

import pytest

from tests.conftest import auth

from .helpers import URL

NUL = "a\x00b"


@pytest.mark.parametrize(("path", "body"), [
    ("bundles/query", {"user_ids": [NUL]}),
    ("bundles/query", {"user_ids": ["u_x"], "conv": NUL}),
    ("history/query", {"user_id": NUL}),
    ("contacts/query", {"q": NUL}),
    ("groups", {"user_ids": [NUL]}),
    ("groups/accept", {"conv": NUL}),
    ("groups/invite", {"conv": "c" * 24, "user_id": NUL}),
    ("inbox/fetch", {"device_id": NUL}),
    ("inbox/ack", {"device_id": "d", "delivery_ids": [NUL]}),
    ("devices/approve", {"device_id": NUL, "approver_device_id": NUL, "challenge_id": NUL, "proof": "x"}),
    ("devices/recover/finish", {"device_id": NUL}),
    ("reports", {"user_id": NUL, "reason": "spam"}),
])
def test_ids_with_control_characters_are_refused(client, make_user, path, body):
    r = client.post(f"{URL}/{path}", json=body, headers=auth(make_user("Ada")))
    assert r.status_code in (200, 404, 422), r.text
    if path != "contacts/query":
        assert r.status_code == 422


def test_a_report_with_a_nul_character_still_reaches_staff(pair, client):
    a, b = pair
    r = client.post(f"{URL}/reports", headers=auth(a.user), json={
        "user_id": b.user.id, "reason": "spam", "note": "look\x00here",
        "messages": [{"conv": "c" * 12, "msg": "m" * 12, "sent": 1, "body": "buy\x00this"}]})
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("over", [
    {"nonce": NUL}, {"ciphertext": NUL}, {"mode": NUL}, {"sender_device_id": NUL}, {"header": {"v": NUL}},
    {"deliveries": [{"device_id": NUL}]}, {"deliveries": [{"device_id": "d", "wrapped_key": {NUL: NUL}}]}])
def test_a_message_with_a_nul_character_is_refused(pair, client, over):
    a, _ = pair
    body = {"mode": "pgp/v1", "header": {}, "ciphertext": "x", "sender_device_id": a.id, "deliveries": []}
    r = client.post(f"{URL}/messages", headers=auth(a.user), json={**body, **over})
    assert 400 <= r.status_code < 500, r.text


def test_a_device_path_with_a_nul_character_is_refused(pair, client):
    a, _ = pair
    assert client.delete(f"{URL}/devices/a%00b", headers=auth(a.user)).status_code == 422
    assert client.post(f"{URL}/inbox/fetch", headers=auth(a.user),
                       json={"device_id": a.id, "after": NUL}).status_code == 422
