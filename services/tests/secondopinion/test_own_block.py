"""A helper cannot find out who asked by blocking suspects and trying again (with a request that is refused anyway)."""
from __future__ import annotations

import pytest

from tests.conftest import auth
from tests.secondopinion.test_ladder import Q, _expert

URL = "/v1/secondopinion/escalations"


@pytest.fixture()
def asked(client, db, make_user):
    asker, helper = make_user("Alice"), make_user("Ex")
    suspects = [make_user(f"S{i}") for i in range(2)]
    _expert(db, helper)
    db.commit()
    e = client.post(URL, headers=auth(asker), json={"question": Q}).json()
    return asker, helper, suspects, f"{URL}/{e['id']}"


@pytest.mark.parametrize("how", ["blocks", "mutes"])
@pytest.mark.parametrize("claimed", [False, True])
def test_every_suspect_gives_the_same_answer(client, asked, how, claimed):
    asker, helper, suspects, url = asked
    h = auth(helper)
    if claimed:
        assert client.post(f"{url}/claim", headers=h, json={"agree_confidentiality": True}).status_code == 200
    seen = []
    for person in [*suspects, asker]:
        assert client.post(f"/v1/moderation/{how}/{person.id}", headers=h).status_code < 300
        r = client.post(f"{url}/answer", headers=h, json={"text": " "}) if claimed else client.post(
            f"{url}/claim", headers=h, json={"agree_confidentiality": False})
        seen.append((r.status_code, r.text, client.get(url, headers=h).json()["state"]))
    assert len(set(seen)) == 1 and seen[0][0] == 400
    # and going through with it works for all of them alike
    r = client.post(f"{url}/answer", headers=h, json={"text": "Use a mixed model."}) if claimed else client.post(
        f"{url}/claim", headers=h, json={"agree_confidentiality": True})
    assert r.status_code == 200, r.text


def test_a_question_given_back_reopens_for_someone_who_blocked_the_asker(client, db, make_user):
    asker, first, second = make_user("Alice"), make_user("Ex"), make_user("Ex two")
    _expert(db, first)
    _expert(db, second)
    db.commit()
    e = client.post(URL, headers=auth(asker), json={"question": Q}).json()
    url = f"{URL}/{e['id']}"
    assert client.post(f"{url}/claim", headers=auth(first), json={"agree_confidentiality": True}).status_code == 200
    client.post(f"/v1/moderation/blocks/{asker.id}", headers=auth(second))
    assert client.post(f"{url}/release", headers=auth(first)).status_code == 200
    assert client.get(url, headers=auth(second)).json()["state"] == "experts"


def test_the_askers_own_block_still_stops_the_helper(client, asked):
    asker, helper, _suspects, url = asked
    client.post(f"/v1/moderation/blocks/{helper.id}", headers=auth(asker))
    r = client.post(f"{url}/claim", headers=auth(helper), json={"agree_confidentiality": True})
    assert r.status_code == 409
