"""Contact rule, confidentiality, expertise, conflicts, honest endings, privacy."""
from datetime import timedelta

import pytest
from fastapi import HTTPException

from agora.core import events
from agora.core.groups import create_group, remove_member
from agora.core.ids import utcnow
from agora.modules.moderation.models import Block, Mute, Report
from agora.modules.secondopinion import api, jobs, service
from agora.modules.secondopinion.models import Answer, Candidate, Escalation, Expert
from tests.conftest import auth
from tests.secondopinion.test_ladder import Q, _expert

SECRET = "Our unpublished glycosyltransferase FUT8 knockout in patient samples loses activity, why?"


def _post(client, user, **body):
    return client.post("/v1/secondopinion/escalations", headers=auth(user), json={"question": Q, **body})


def _inbox(client, user):
    return client.get("/v1/secondopinion/inbox", headers=auth(user)).json()


def test_confidential_teaser_and_notifications_carry_nothing_of_the_question(client, db, make_user):
    alice, bob, ex = make_user("Alice"), make_user("Bob"), make_user("Ex")
    create_group(db, "Lab", alice.id, [bob.id])
    _expert(db, ex, fields=("Glycobiology knockout",))
    db.commit()
    eid = client.post("/v1/secondopinion/escalations", headers=auth(alice), json={"question": SECRET}).json()["id"]
    esc = db.get(Escalation, eid)
    service.advance(db, esc, utcnow() + timedelta(minutes=31))
    db.commit()
    secret_words = ("fut8", "glycosyltransferase", "patient", "unpublished", "activity")
    for user in (bob, ex):
        seen = str(_inbox(client, user)).lower() + str(client.get("/v1/notifications", headers=auth(user)).json()).lower()
        assert not [w for w in secret_words if w in seen], seen
    assert _inbox(client, ex)[0]["teaser"] == "A confidential question in Glycobiology knockout."


def test_open_question_is_not_in_the_notification(client, db, make_user):
    alice, bob = make_user("Alice"), make_user("Bob")
    create_group(db, "Lab", alice.id, [bob.id])
    db.commit()
    _post(client, alice, confidential=False)
    assert _inbox(client, bob)[0]["question"] == Q
    assert "HEK293" not in str(client.get("/v1/notifications", headers=auth(bob)).json())


def test_a_block_after_asking_closes_the_door(client, db, make_user):
    alice, bob = make_user("Alice"), make_user("Bob")
    create_group(db, "Lab", alice.id, [bob.id])
    db.commit()
    eid = _post(client, alice, confidential=False).json()["id"]
    db.add(Block(blocker_id=alice.id, blocked_id=bob.id))
    db.commit()
    row = _inbox(client, bob)[0]
    assert row["question"] is None and row["actions"] == [] and row["state"] == "closed"
    r = client.post(f"/v1/secondopinion/escalations/{eid}/claim", headers=auth(bob), json={})
    assert r.status_code == 409


def test_leaving_the_group_ends_a_teammates_access(client, db, make_user):
    alice, bob = make_user("Alice"), make_user("Bob")
    g = create_group(db, "Lab", alice.id, [bob.id])
    db.commit()
    eid = _post(client, alice, confidential=False, group_id=g.id).json()["id"]
    remove_member(db, g.id, bob.id)
    db.commit()
    assert _inbox(client, bob)[0]["question"] is None
    assert client.post(f"/v1/secondopinion/escalations/{eid}/claim", headers=auth(bob), json={}).status_code == 409


def test_muted_asker_is_never_pinged(db, make_user):
    alice, bob = make_user("Alice"), make_user("Bob")
    create_group(db, "Lab", alice.id, [bob.id])
    db.add(Mute(muter_id=bob.id, muted_id=alice.id))
    db.flush()
    assert api.escalate(db, alice.id, Q, "other", None)["state"] == "expired"


def test_unverified_works_are_never_expertise(db, make_user, monkeypatch):
    from agora.modules.integrations import api as integ
    from agora.modules.secondopinion import ladder

    alice, ex = make_user("Alice"), make_user("Ex")
    work = {"title": "CRISPR knockout screens in HEK293", "topics": [], "unverified": True}
    monkeypatch.setattr(integ, "works_for", lambda db, uid: [work])
    ev = ladder.compute_evidence(db, ex.id, ["CRISPR"])
    assert ev == {"n_works": 0, "fields": {"CRISPR": {"n": 0, "titles": []}}}
    db.add(Expert(user_id=ex.id, fields=["CRISPR"], evidence=ev))
    db.flush()
    assert api.escalate(db, alice.id, Q, "other", None)["state"] == "expired"


@pytest.mark.parametrize("tie", ["coauthor_unverified", "institution", "email_domain"])
def test_conflicted_experts_are_not_asked(db, make_user, monkeypatch, tie):
    from agora.modules.integrations import api as integ

    domain = "@uni-x.edu" if tie == "email_domain" else "@example.org"
    alice, ex = make_user("Alice", email=f"a{domain}"), make_user("Ex", email=f"e{domain}")
    _expert(db, ex, institution="University of Toronto")
    if tie == "coauthor_unverified":
        monkeypatch.setattr(integ, "own_author_keys", lambda db, u: {"a1"} if u == ex.id else set())
        monkeypatch.setattr(integ, "coauthor_keys", lambda db, u: {"https://openalex.org/A1"} if u == alice.id else set())
    if tie == "institution":
        db.add(Expert(user_id=alice.id, fields=["x"], available=False, institution="the university, Toronto"))
    db.flush()
    assert api.escalate(db, alice.id, Q, "other", None)["state"] == "expired"


def test_weekly_cap_and_pause(db, make_user):
    alice, ex = make_user("Alice"), make_user("Ex")
    _expert(db, ex, weekly_cap=1)
    first = api.escalate(db, alice.id, Q, "other", None)
    second = api.escalate(db, alice.id, Q, "other", None)
    api.claim(db, first["id"], ex.id, agree_confidentiality=True)
    with pytest.raises(HTTPException) as e:
        api.claim(db, second["id"], ex.id, agree_confidentiality=True)
    assert e.value.status_code == 409
    assert api.escalate(db, alice.id, Q, "other", None)["state"] == "expired"


def test_everyone_declining_ends_at_once(client, db, make_user):
    alice, ex = make_user("Alice"), make_user("Ex")
    _expert(db, ex)
    db.commit()
    eid = _post(client, alice).json()["id"]
    assert client.post(f"/v1/secondopinion/escalations/{eid}/decline", headers=auth(ex)).status_code == 200
    st = client.get(f"/v1/secondopinion/escalations/{eid}", headers=auth(alice)).json()
    assert st["state"] == "expired" and st["ended_why"] == "everyone_declined" and st["actions"] == []


def test_claimer_can_give_it_back_and_late_answers_are_refused(client, db, make_user):
    alice, ex1, ex2 = make_user("Alice"), make_user("Ex1"), make_user("Ex2")
    _expert(db, ex1)
    db.commit()
    eid = _post(client, alice).json()["id"]
    url = f"/v1/secondopinion/escalations/{eid}"
    client.post(f"{url}/claim", headers=auth(ex1), json={"agree_confidentiality": True})
    _expert(db, ex2)
    db.commit()
    assert client.post(f"{url}/release", headers=auth(ex2)).status_code == 404  # not asked yet: no existence leak
    assert client.post(f"{url}/release", headers=auth(ex1)).status_code == 200
    assert client.get(url, headers=auth(ex1)).json()["question"] is None
    assert client.post(f"{url}/claim", headers=auth(ex2), json={"agree_confidentiality": True}).status_code == 200
    esc = db.get(Escalation, eid)
    db.refresh(esc)
    esc.step_deadline = utcnow() - timedelta(minutes=1)
    db.commit()
    assert client.post(f"{url}/answer", headers=auth(ex2), json={"text": "late"}).status_code in (403, 409)


def test_cancel_closes_it_for_everyone_and_stops_showing_it(client, db, make_user):
    alice, ex = make_user("Alice"), make_user("Ex")
    _expert(db, ex)
    db.commit()
    eid = _post(client, alice).json()["id"]
    url = f"/v1/secondopinion/escalations/{eid}"
    client.post(f"{url}/claim", headers=auth(ex), json={"agree_confidentiality": True})
    assert client.post(f"{url}/cancel", headers=auth(alice)).json()["state"] == "cancelled"
    assert client.get(url, headers=auth(ex)).json()["question"] is None


def test_paid_controls_are_unreachable_while_off(client, db, make_user, monkeypatch):
    alice, ex = make_user("Alice"), make_user("Ex")
    assert client.get("/v1/secondopinion/config", headers=auth(alice)).json()["paid"] is False
    assert _post(client, alice, max_price_minor=100).status_code == 400
    r = client.put("/v1/secondopinion/expert", headers=auth(ex), json={"fields": ["x"], "price_minor": 100})
    assert r.status_code == 400
    eid = _post(client, alice).json()["id"]
    url = f"/v1/secondopinion/escalations/{eid}/approve-spend"
    assert client.post(url, headers=auth(alice)).status_code == 404
    # the flag alone is not enough: escrow (money) must run too
    monkeypatch.setenv("AGORA_FLAG_SECONDOPINION_PAID", "1")
    monkeypatch.delenv("AGORA_PAYMENTS_ACTIVATED")
    assert client.get("/v1/secondopinion/config", headers=auth(alice)).json()["paid"] is False
    assert _post(client, alice, max_price_minor=100).status_code == 400


def test_helpful_only_once(db, make_user):
    alice, ex = make_user("Alice"), make_user("Ex")
    _expert(db, ex)
    st = api.escalate(db, alice.id, Q, "other", None)
    api.claim(db, st["id"], ex.id, agree_confidentiality=True)
    api.answer(db, st["id"], ex.id, "a")
    api.mark_helpful(db, st["id"], alice.id, True)
    with pytest.raises(HTTPException):
        api.mark_helpful(db, st["id"], alice.id, True)


def test_reports_reach_moderators_without_naming_the_asker_to_the_helper(client, db, make_user):
    alice, ex = make_user("Alice"), make_user("Ex")
    _expert(db, ex)
    db.commit()
    eid = _post(client, alice).json()["id"]
    url = f"/v1/secondopinion/escalations/{eid}"
    assert client.post(f"{url}/report", headers=auth(ex), json={"reason": "nonsense"}).status_code == 422
    assert client.post(f"{url}/report", headers=auth(ex), json={"reason": "spam"}).status_code == 201
    assert client.post(f"{url}/report", headers=auth(ex), json={"reason": "spam"}).status_code == 409
    rep = db.query(Report).one()
    assert rep.target_user_id == alice.id and rep.reporter_id is None
    client.post(f"{url}/claim", headers=auth(ex), json={"agree_confidentiality": True})
    trail = client.get(f"{url}/audit", headers=auth(alice)).json()
    assert "reported" not in [a["action"] for a in trail]


def test_credentials_hide_non_experts_and_blocked(client, db, make_user):
    alice, bob = make_user("Alice"), make_user("Bob")
    assert client.get(f"/v1/secondopinion/experts/{bob.id}", headers=auth(alice)).status_code == 404
    _expert(db, bob)
    db.commit()
    body = client.get(f"/v1/secondopinion/experts/{bob.id}", headers=auth(alice)).json()
    assert "persona" not in body and body["verified"]
    db.add(Block(blocker_id=bob.id, blocked_id=alice.id))
    db.commit()
    assert client.get(f"/v1/secondopinion/experts/{bob.id}", headers=auth(alice)).status_code == 404


def test_banned_expert_is_withdrawn(db, make_user):
    alice, ex1, ex2 = make_user("Alice"), make_user("Ex1"), make_user("Ex2")
    _expert(db, ex1)
    st = api.escalate(db, alice.id, Q, "other", None)
    api.claim(db, st["id"], ex1.id, agree_confidentiality=True)
    _expert(db, ex2)
    ex1.status = "banned"
    db.flush()
    events.publish(db, "user.banned", {"user_id": ex1.id})
    esc = db.get(Escalation, st["id"])
    assert esc.state == "experts" and esc.claimed_by is None
    events.publish(db, "user.deactivated", {"user_id": alice.id})
    assert esc.state == "cancelled"


def test_delete_removes_every_trace_of_the_text(db, make_user):
    alice, ex = make_user("Alice"), make_user("Ex")
    _expert(db, ex)
    st = api.escalate(db, alice.id, Q, "agent", "a1", confidential=True)
    api.claim(db, st["id"], ex.id, agree_confidentiality=True)
    api.answer(db, st["id"], ex.id, "Because of HEK293 things")
    events.publish(db, "user.deleted", {"user_id": alice.id})
    esc = db.get(Escalation, st["id"])
    assert esc.context_id is None and db.query(Answer).one().text == "[deleted]"
    events.publish(db, "user.deleted", {"user_id": ex.id})
    assert db.query(Candidate).count() == 0 and db.query(Expert).count() == 0


def test_stats_are_counts_only_for_staff(client, db, make_user):
    alice = make_user("Alice")
    _post(client, alice)
    assert client.get("/v1/secondopinion/stats", headers=auth(alice)).status_code == 403
    body = client.get("/v1/secondopinion/stats", headers=auth(alice, "moderator")).json()
    assert body["asked"] == 1 and body["no_one_available"] == 1 and alice.id not in str(body)
    assert jobs.refresh_evidence(db, utcnow() + timedelta(days=2)) == 0
