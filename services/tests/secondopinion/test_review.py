"""Who asked stays secret, a question outlives one helper, who counts as a teammate, embedding once."""
from datetime import timedelta

import pytest

from agora.core.embeddings import HashingEmbedder
from agora.core.groups import create_group
from agora.core.ids import utcnow
from agora.modules.secondopinion import api, jobs, ladder, service
from agora.modules.secondopinion.models import Candidate, Escalation, Expert
from tests.conftest import auth
from tests.secondopinion.test_ladder import Q, _expert

U = "/v1/secondopinion/escalations"


def _ask(client, u, **kw):
    r = client.post(U, headers=auth(u), json={"question": Q, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def _do(client, u, eid, act, **body):
    if act == "claim":
        body = {"agree_confidentiality": True}
    return client.post(f"{U}/{eid}/{act}", headers=auth(u), json=body)


def _block(client, who, whom):
    assert client.post(f"/v1/moderation/blocks/{whom.id}", headers=auth(who)).status_code == 201


@pytest.fixture
def pair(client, db, make_user):
    alice, ex = make_user("Alice Asker"), make_user("Ex")
    _expert(db, ex)
    db.commit()
    return alice, ex, _ask(client, alice)["id"]


@pytest.mark.parametrize("show", [False, True])
def test_it_helped_names_the_asker_only_when_they_choose_to(client, pair, show):
    alice, ex, eid = pair
    _do(client, ex, eid, "claim")
    _do(client, ex, eid, "answer", text="Use a second guide.")
    r = _do(client, alice, eid, "helpful", helpful=True, **({"show_name": True} if show else {}))
    assert r.status_code == 200 and bool(r.json()["assist_id"]) is show
    seen = (client.get("/v1/assists/received", headers=auth(ex)).text + client.get(f"{U}/{eid}", headers=auth(ex)).text
            + client.get(f"{U}/{eid}/audit", headers=auth(ex)).text
            + client.get("/v1/notifications", headers=auth(ex)).text)
    assert ((alice.id in seen) or ("Alice Asker" in seen)) is show
    assert eid not in client.get("/v1/assists/received", headers=auth(ex)).text  # never which question


@pytest.mark.parametrize("stage", ["asked", "claimed"])
def test_a_helper_cannot_find_the_asker_by_blocking_suspects(client, pair, stage):
    alice, ex, eid = pair
    if stage == "claimed":
        _do(client, ex, eid, "claim")

    def seen():
        return [client.get(f"{U}/{eid}", headers=auth(ex)).json(),
                client.get("/v1/secondopinion/inbox", headers=auth(ex)).json()]

    before = seen()
    _block(client, ex, alice)
    assert seen() == before
    r = _do(client, ex, eid, "claim") if stage == "asked" else _do(client, ex, eid, "answer", text="x")
    assert r.status_code == 409 and r.json()["detail"] == "this question is no longer open"
    assert client.get(f"{U}/{eid}", headers=auth(ex)).json()["state"] == "closed"  # and it stays that way
    assert client.get(f"{U}/{eid}", headers=auth(alice)).json()["state"] == "expired"


def test_the_asker_blocking_a_helper_moves_the_question_on(client, db, make_user, pair):
    alice, ex, eid = pair
    _do(client, ex, eid, "claim")
    other = make_user("Other")
    _expert(db, other)
    db.commit()
    _block(client, alice, ex)
    assert client.get(f"{U}/{eid}", headers=auth(ex)).json()["question"] is None
    assert client.get(f"{U}/{eid}", headers=auth(alice)).json()["state"] == "experts"
    assert _do(client, other, eid, "claim").status_code == 200


@pytest.mark.parametrize("team", [False, True])
def test_giving_a_question_back_opens_it_to_the_others_again(client, db, make_user, team):
    alice, xs = make_user("Alice"), [make_user(f"X{i}") for i in range(5)]
    if team:
        create_group(db, "Lab", alice.id, [x.id for x in xs])
    else:
        for x in xs:
            _expert(db, x)
    db.commit()
    eid = _ask(client, alice)["id"]
    _do(client, xs[4], eid, "decline")
    assert _do(client, xs[0], eid, "claim").status_code == 200
    assert _do(client, xs[1], eid, "claim").status_code == 409
    assert _do(client, xs[0], eid, "release").status_code == 200
    view = client.get(f"{U}/{eid}", headers=auth(alice)).json()
    assert view["state"] == ("team" if team else "experts") and view["ended_why"] is None and view["step_deadline"]
    assert client.get(f"{U}/{eid}", headers=auth(xs[0])).json()["state"] == "closed"
    assert client.get(f"{U}/{eid}", headers=auth(xs[4])).json()["state"] == "closed"  # a no stays a no
    assert _do(client, xs[1], eid, "claim").status_code == 200
    service.advance(db, db.get(Escalation, eid), utcnow() + timedelta(hours=3))  # a no-show does the same
    db.commit()
    assert _do(client, xs[2], eid, "claim").status_code == 200
    assert _do(client, xs[2], eid, "answer", text="Here you go").status_code == 200
    db.expire_all()
    assert not db.query(Candidate).filter(Candidate.status.in_(("notified", "waiting"))).count()


def test_reopening_respects_the_askers_deadline(client, db, make_user):
    alice, xs = make_user("Alice"), [make_user(f"X{i}") for i in range(3)]
    for x in xs:
        _expert(db, x)
    db.commit()
    eid = _ask(client, alice, deadline_minutes=60)["id"]
    _do(client, xs[0], eid, "claim")
    _do(client, xs[0], eid, "release")
    db.expire_all()
    esc = db.get(Escalation, eid)
    assert service.aware(esc.step_deadline) <= service.aware(esc.deadline_at)


def test_helping_teammates_does_not_use_up_the_weekly_number(client, db, make_user):
    a, b, c = make_user("A"), make_user("B"), make_user("C")
    create_group(db, "Lab", a.id, [b.id])
    _expert(db, b, weekly_cap=1)
    db.commit()
    assert _do(client, b, _ask(client, a)["id"], "claim").status_code == 200
    outside = _ask(client, c)
    assert outside["state"] == "experts" and _do(client, b, outside["id"], "claim").status_code == 200
    assert _ask(client, c)["state"] == "expired"


def test_a_big_team_is_asked_in_turns_and_never_as_outsiders(client, db, make_user):
    a, ms = make_user("A"), [make_user(f"M{i}") for i in range(7)]
    create_group(db, "Lab", a.id, [m.id for m in ms])
    for m in ms:
        _expert(db, m)
    db.commit()
    eid = _ask(client, a)["id"]
    first = {c.user_id for c in db.query(Candidate)}
    assert len(first) == 5
    for m in ms:
        if m.id in first:
            _do(client, m, eid, "decline")
    db.expire_all()
    assert {c.user_id for c in db.query(Candidate)} == {m.id for m in ms} and api.status(db, eid)["state"] == "team"
    service.advance(db, db.get(Escalation, eid), utcnow() + timedelta(minutes=31))
    assert api.status(db, eid)["state"] == "expired" and {c.step for c in db.query(Candidate)} == {"team"}


def test_people_in_an_open_discussion_are_not_teammates(client, db, make_user):
    a, s = make_user("A"), make_user("Stranger")
    g = create_group(db, "Public room", a.id, [s.id], kind="discuss")
    db.commit()
    assert _ask(client, a, group_id=g.id)["state"] == "expired" and db.query(Candidate).count() == 0


@pytest.mark.parametrize("domain,expected", [
    ("cs.oxbridge.edu", "oxbridge.edu"), ("oxbridge.edu", "oxbridge.edu"), ("Mail.Med.X.ac.uk", "x.ac.uk"),
    ("x.ac.uk", "x.ac.uk"), ("a.b.x.edu.au", "x.edu.au"), ("phys.ethz.ch", "ethz.ch"), ("lab.x.co.jp", "x.co.jp"), ("", "")])
def test_registrable_domain(domain, expected):
    assert ladder.registrable(domain) == expected


@pytest.mark.parametrize("one,two,conflict", [
    ("cs.oxbridge.edu", "oxbridge.edu", True), ("a.x.ac.uk", "b.x.ac.uk", True), ("x.ac.uk", "y.ac.uk", False),
    ("yahoo.co.uk", "yahoo.co.uk", False), ("gmail.com", "gmail.com", False)])
def test_same_institution_by_mail_domain(client, db, make_user, one, two, conflict):
    a, b = make_user("A", email=f"a@{one}"), make_user("B", email=f"b@{two}")
    _expert(db, b)
    db.commit()
    assert _ask(client, a)["state"] == ("expired" if conflict else "experts")


def test_experts_are_embedded_once_until_what_they_know_changes(client, db, make_user, monkeypatch):
    a, seen = make_user("A"), []
    for i in range(12):
        _expert(db, make_user(f"E{i}"))
    db.commit()
    real = HashingEmbedder.embed
    monkeypatch.setattr(HashingEmbedder, "embed", lambda self, texts: (seen.extend(texts), real(self, texts))[1])
    _ask(client, a)
    seen.clear()
    _ask(client, a)
    assert sum("knockout screens" in t for t in seen) == 0
    ex = db.query(Expert).first()
    ex.evidence = {"n_works": 1, "fields": {"Optics": {"n": 1, "titles": ["Lasers"]}}}
    ex.fields = ["Optics"]
    db.commit()
    seen.clear()
    _ask(client, a)
    assert [t for t in seen if "Lasers" in t] == ["Optics Lasers"]
    assert jobs.refresh_evidence(db, utcnow() + timedelta(days=2)) == 12


def test_a_cancelled_question_explains_itself_to_the_helper(client, pair):
    alice, ex, eid = pair
    _do(client, ex, eid, "claim")
    _do(client, alice, eid, "cancel")
    one = client.get(f"{U}/{eid}", headers=auth(ex)).json()
    row = client.get("/v1/secondopinion/inbox", headers=auth(ex)).json()[0]
    assert one["question"] is None and "cancelled" in one["closed_note"] and row["closed_note"] == one["closed_note"]
