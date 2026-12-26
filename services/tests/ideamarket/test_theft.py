"""Trying to steal a sealed idea: nobody but the originator and a builder who signed learns the text, or can confirm a
guess of it, or finds out that a private idea exists."""
from __future__ import annotations

import hashlib

import pytest

from agora.modules.ideamarket import api, service
from agora.modules.ideamarket.models import Idea
from agora.modules.seal import api as seal_api
from agora.modules.seal.verify import verify_bundle
from tests.conftest import auth
from tests.ideamarket.test_flow import BODY, MARK, SECRET, P, act, interest, ok, post, signed

pytestmark = pytest.mark.usefixtures("_on")
GUESS = hashlib.sha256(SECRET.encode()).hexdigest()


@pytest.fixture
def _on(monkeypatch):
    monkeypatch.setenv("AGORA_FLAG_IDEAMARKET", "1")


def test_a_guess_of_the_text_cannot_be_confirmed_by_anyone(client, make_user, db):
    owner, builder, other = make_user(), make_user(), make_user()
    idea = post(client, owner)
    mid = ok(interest(client, idea["id"], builder))["id"]
    seen = [client.get(f"{P}/ideas", headers=auth(other)), client.get(f"{P}/ideas/{idea['id']}", headers=auth(other)),
            client.get(f"{P}/matches/{mid}", headers=auth(builder)), client.get("/v1/seal/chain", headers=auth(other)),
            client.get("/v1/notifications", headers=auth(owner))]
    for r in seen:
        assert GUESS not in r.text and GUESS[:16] not in r.text and MARK not in r.text
    row = db.get(Idea, idea["id"])
    assert row.sha256 != GUESS and row.salt_enc and GUESS not in str(seal_api.get_seal(db, row.seal_id))


def test_without_the_seal_module_the_id_does_not_give_the_fingerprint_away(client, make_user, monkeypatch):
    monkeypatch.setattr(service, "_seal", lambda db, owner, value, salt: service.local_seal_id())
    idea = post(client, make_user())
    assert GUESS[:16] not in idea["seal_id"]


def test_the_signed_builder_can_check_the_text_against_the_agreement(client, make_user):
    owner, builder = make_user(), make_user()
    iid, mid = signed(client, owner, builder)
    seen = ok(client.get(f"{P}/ideas/{iid}", headers=auth(builder)))
    assert seen["full_text"] == SECRET
    value = service.sealed_value(seen["full_text"], seen["secret_code"])
    assert value == seen["sha256"] and value in ok(client.get(f"{P}/matches/{mid}", headers=auth(builder)))["agreement"]
    assert ok(client.get(f"{P}/ideas/{iid}", headers=auth(make_user())))["secret_code"] is None


def test_the_originators_proof_file_still_proves_the_text(client, make_user):
    owner = make_user()
    idea = post(client, owner)
    proof = ok(client.get(f"/v1/seal/{idea['seal_id']}/proof", headers=auth(owner)))
    assert verify_bundle(proof, content=SECRET.encode())["ok"] and not verify_bundle(proof, content=b"another idea")["ok"]


def test_an_idea_is_private_until_its_owner_publishes_it_and_says_they_read_the_warning(client, make_user, db):
    owner, other = make_user(), make_user()
    body = {k: v for k, v in BODY.items()}
    idea = ok(client.post(f"{P}/ideas", json=body, headers=auth(owner)))
    iid = idea["id"]
    assert idea["status"] == "private"
    h = auth(other)
    assert client.get(f"{P}/ideas/{iid}", headers=h).json() == client.get(f"{P}/ideas/nope", headers=h).json()
    assert ok(client.get(f"{P}/ideas", headers=h))["items"] == []
    assert api.teaser_card(db, iid) is None
    for path, json in ((f"ideas/{iid}/interest", {"pitch": "x"}), (f"ideas/{iid}/scores", {"novelty": 1, "specificity": 1, "feasibility": 1}),
                       (f"ideas/{iid}/report", {"reason": "spam"})):
        assert client.post(f"{P}/{path}", json=json, headers=h).status_code == 404
    assert client.post(f"{P}/ideas/{iid}/invite", json={"user_id": other.id}, headers=auth(owner)).status_code == 409
    # the hint about similar ideas must not name it to others
    theirs = post(client, other)
    assert iid not in client.post(f"{P}/ideas/{theirs['id']}/prior-art", headers=h).text
    for bad in ({}, {"acknowledge_disclosure": False}):
        r = client.post(f"{P}/ideas/{iid}/publish", json=bad, headers=auth(owner))
        assert r.status_code == 409 and "patent" in r.json()["detail"]
    assert client.post(f"{P}/ideas/{iid}/publish", json={"acknowledge_disclosure": True}, headers=h).status_code == 404
    out = ok(client.post(f"{P}/ideas/{iid}/publish", json={"acknowledge_disclosure": True}, headers=auth(owner)))
    assert out["status"] == "sealed" and ok(client.get(f"{P}/ideas/{iid}", headers=h))["full_text"] is None


def test_every_way_to_put_words_in_public_needs_the_yes(client, make_user):
    owner = make_user()
    h = auth(owner)
    r = client.post(f"{P}/ideas", json={**BODY, "publish": True}, headers=h)
    assert r.status_code == 409 and "patent" in r.json()["detail"]
    iid = post(client, owner)["id"]
    assert client.patch(f"{P}/ideas/{iid}", json={"teaser": "It uses a perovskite layer."}, headers=h).status_code == 409
    ok(client.patch(f"{P}/ideas/{iid}", json={"teaser": "It uses a perovskite layer.", "acknowledge_disclosure": True}, headers=h))
    ok(client.patch(f"{P}/ideas/{iid}", json={"terms": {"years": 3}}, headers=h))  # nothing new becomes public
    ok(client.post(f"{P}/ideas/{iid}/withdraw", headers=h))
    assert client.post(f"{P}/ideas/{iid}/reopen", headers=h).status_code == 409
    ok(client.post(f"{P}/ideas/{iid}/reopen", json={"acknowledge_disclosure": True}, headers=h))


def test_a_private_idea_cannot_be_reopened_around_the_warning(client, make_user):
    owner = make_user()
    iid = ok(client.post(f"{P}/ideas", json=BODY, headers=auth(owner)))["id"]
    assert client.post(f"{P}/ideas/{iid}/reopen", headers=auth(owner)).status_code == 409


def test_an_old_idea_with_a_plain_fingerprint_shows_it_to_nobody_else(client, make_user, db):
    owner, other = make_user(), make_user()
    iid = post(client, owner)["id"]
    row = db.get(Idea, iid)
    row.sha256, row.salt_enc = GUESS, None
    db.commit()
    assert GUESS not in client.get(f"{P}/ideas/{iid}", headers=auth(other)).text
    m = ok(interest(client, iid, other))
    assert GUESS not in str(m)


def test_a_blocked_or_deleted_account_gives_nothing(client, make_user, db):
    owner, builder = make_user(), make_user()
    iid, mid = signed(client, owner, builder)
    act(client, mid, "overlap", builder, {"existing_work": "x"})
    api.delete_user_data(db, owner.id)
    db.commit()
    r = client.get(f"{P}/ideas/{iid}", headers=auth(builder))
    assert MARK not in r.text and (r.status_code == 404 or r.json()["secret_code"] is None)
