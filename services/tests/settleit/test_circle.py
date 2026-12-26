"""Asking somebody one of the two knows to run the test: works with private profiles, needs both, tells nobody's ties."""
import pytest

from agora.core import groups
from agora.modules.settleit.models import SIDispute
from tests.conftest import auth
from tests.settleit.test_settleit import sealed

D = "/v1/settleit/disputes"


@pytest.fixture
def world(client, db, make_user, monkeypatch):
    """Ann knows Cy and Zed; Ben knows Cy as well, and Bo. Nobody shows a public profile."""
    a, b, cy, bo, zed = (make_user(n) for n in ("Ann", "Ben", "Cy", "Bo", "Zed"))
    pairs = [{a.id, cy.id}, {b.id, cy.id}, {b.id, bo.id}]
    from agora.modules.requests import api as req

    monkeypatch.setattr(req, "are_connected", lambda db, x, y: {x, y} in pairs)
    monkeypatch.setattr(req, "connections_of", lambda db, u: [next(iter(p - {u})) for p in pairs if u in p])
    groups.create_group(db, "Reading club", a.id, [zed.id])
    db.commit()
    return sealed(client, a, b), a, b, cy, bo, zed


def _circle(client, did, who, q=""):
    r = client.get(f"{D}/{did}/lab-circle", params={"q": q}, headers=auth(who))
    assert r.status_code == 200, r.text
    return {x["display_name"]: x["why"] for x in r.json()}


def _ask(client, did, who, lab, **kw):
    return client.post(f"{D}/{did}/lab", json={"lab_user_id": lab.id, "from_circle": True, **kw}, headers=auth(who))


def _approve(client, did, who, **kw):
    return client.post(f"{D}/{did}/lab/approve", json=kw, headers=auth(who))


def test_each_side_is_offered_only_their_own_people(client, world, make_user):
    did, a, b, *_ = world
    assert _circle(client, did, a) == {"Cy": "Your connection", "Zed": "In Reading club with you"}
    assert _circle(client, did, b) == {"Bo": "Your connection", "Cy": "Your connection"}
    assert _circle(client, did, a, "ze") == {"Zed": "In Reading club with you"}
    assert client.get(f"{D}/{did}/lab-circle", headers=auth(make_user())).status_code == 404


def test_both_agree_and_the_record_says_who_knew_the_runner(client, world):
    did, a, b, _cy, _bo, zed = world
    d = _ask(client, did, a, zed)
    assert d.status_code == 200 and d.json()["status"] == "sealed" and d.json()["runner_known_to"] == ["A"]
    seen = client.get(f"{D}/{did}", headers=auth(b)).json()
    assert seen["names"]["runner"] and seen["runner_known_to"] == ["A"] and seen["you_know_runner"] is False
    assert client.get(f"{D}/{did}", headers=auth(zed)).status_code == 404  # not asked before both agree
    assert _approve(client, did, b).json()["status"] == "lab_pending"
    r = client.post(f"{D}/{did}/lab/answer", json={"accept": True}, headers=auth(zed))
    assert r.status_code == 200 and r.json()["status"] == "running"
    assert client.get(f"{D}/{did}", headers=auth(a)).json()["page"]["runner_known_to"] == ["A"]


def test_a_tie_of_the_other_side_is_told_to_nobody_but_them(client, world):
    did, a, b, cy, *_ = world
    d = _ask(client, did, a, cy)
    assert d.status_code == 200  # nothing in the answer hints that Ben knows Cy too
    assert d.json()["runner_known_to"] == ["A"] and d.json()["you_know_runner"] is False
    assert client.get(f"{D}/{did}", headers=auth(a)).json()["you_know_runner"] is False
    assert client.get(f"{D}/{did}", headers=auth(b)).json()["you_know_runner"] is True
    assert _approve(client, did, b).status_code == 409  # has to be said first
    assert client.get(f"{D}/{did}", headers=auth(a)).json()["runner_known_to"] == ["A"]
    said = _approve(client, did, b, know_them=True).json()
    assert said["status"] == "lab_pending" and said["runner_known_to"] == ["A", "B"]
    assert client.post(f"{D}/{did}/lab/answer", json={"accept": True}, headers=auth(cy)).json()["status"] == "running"


def test_only_people_the_proposer_knows(client, world, make_user):
    did, a, b, _cy, bo, _zed = world
    for who in (bo, make_user("Stranger")):
        r = _ask(client, did, a, who)
        assert r.status_code == 409 and "your own connections" in r.json()["detail"]
    # without saying where the person comes from, the old rule stands
    r = client.post(f"{D}/{did}/lab", json={"lab_user_id": bo.id}, headers=auth(b))
    assert r.status_code == 409 and "connected to you" in r.json()["detail"]


def test_blocks_and_shared_papers_still_rule_out(client, world, monkeypatch):
    from agora.modules.integrations import api as integ
    from agora.modules.settleit import common

    did, a, b, cy, _bo, zed = world
    real = common.blocked
    monkeypatch.setattr(common, "blocked", lambda db, x, y: {x, y} == {b.id, zed.id} or real(db, x, y))
    assert _ask(client, did, a, zed).status_code == 200  # Ann learns nothing about Ben and Zed
    r = _approve(client, did, b, know_them=True)
    assert r.status_code == 409 and "block" not in r.json()["detail"]
    assert client.post(f"{D}/{did}/lab/reject", headers=auth(b)).json()["runner_known_to"] == []
    monkeypatch.setattr(common, "blocked", lambda db, x, y: {x, y} == {a.id, zed.id} or real(db, x, y))
    assert "Zed" not in _circle(client, did, a) and _ask(client, did, a, zed).status_code == 409
    monkeypatch.setattr(common, "blocked", real)
    monkeypatch.setattr(integ, "coauthor_keys", lambda db, uid: {"k"} if uid in (a.id, cy.id) else set())
    assert _ask(client, did, a, cy).status_code == 409


def test_a_tie_that_appears_later_stops_the_runner(client, db, world):
    did, a, b, _cy, _bo, zed = world
    _ask(client, did, a, zed)
    _approve(client, did, b)
    groups.create_group(db, "New", b.id, [zed.id])
    db.commit()
    assert client.post(f"{D}/{did}/lab/answer", json={"accept": True}, headers=auth(zed)).status_code == 409


def test_not_for_agents_minors_or_the_two_themselves(client, db, world, make_user):
    did, a, _b, *_ = world
    bot, teen = make_user("Bot", is_agent=True), make_user("Teen", adult_confirmed=False, age_checked=True)
    groups.create_group(db, "Mixed", a.id, [bot.id, teen.id, _b.id])
    db.commit()
    assert not {"Bot", "Teen", "Ben", "Ann"} & set(_circle(client, did, a))
    assert _ask(client, did, a, bot).status_code == 409 and _ask(client, did, a, teen).status_code == 409


def test_both_sides_can_name_the_same_person(client, db, world):
    did, a, b, cy, *_ = world
    _ask(client, did, a, cy)
    r = _ask(client, did, b, cy)
    assert r.status_code == 200 and r.json()["status"] == "lab_pending" and r.json()["runner_known_to"] == ["A", "B"]
    db.expire_all()
    assert db.get(SIDispute, did).lab_known_by == ["A", "B"]
