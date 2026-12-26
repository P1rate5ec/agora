"""Labs, claims, asking and the conversation itself. What must never leak is in test_anonymity.py."""
from __future__ import annotations

from datetime import timedelta

from agora.core import events
from agora.core.ids import utcnow
from agora.modules.labrefs import api, cleanup
from agora.modules.labrefs.models import Inquiry, Invite, Lab, Message, Thread
from tests.conftest import auth

from .lab import ANSWERS, BASE, HEAD, World, _flag, iD, paper, w  # noqa: F401


def test_flag_off_is_404_and_the_job_does_nothing(client, db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_FLAG_LABREFS", "0")
    r = client.get(f"{BASE}/labs", headers=auth(make_user()))
    assert r.status_code == 404 and r.json() == {"detail": "feature not enabled"}
    assert cleanup.tick(db) == {"skipped": "off", "closed": 0, "forgotten": 0}


def test_agents_get_nothing(w):  # noqa: F811
    agent = w.make_user(is_agent=True)
    assert w.ask(agent).status_code == 403
    for path in ("/labs", "/inbox", "/inquiries", "/threads", "/affiliations/me"):
        assert w.get(agent, path).status_code == 403


def test_ready_made_questions_first(w):  # noqa: F811
    alum = w.alums[0]
    w.ok(w.ask(), 201)
    tid = w.accept(alum)
    assert w.post(w.asker, f"/threads/{tid}/answers", ANSWERS).status_code == 404  # only the one who was there answers
    assert w.post(alum, f"/threads/{tid}/answers", {"hours": 9}).status_code == 422
    assert w.post(alum, f"/threads/{tid}/answers", {}).status_code == 400  # nothing answered
    w.ok(w.post(alum, f"/threads/{tid}/answers", {"hours": 1}))
    seen = w.ok(w.post(alum, f"/threads/{tid}/answers", {"mentoring": 4, "would_join_again": "unsure"}))  # may still change it
    assert seen["answers"] == {"mentoring": 4, "would_join_again": "unsure"} and seen["answers_editable"]
    w.later(days=3)
    assert w.post(alum, f"/threads/{tid}/answers", ANSWERS).status_code == 409  # passed on: fixed
    seen = w.ok(w.get(w.asker, f"/threads/{tid}"))
    assert seen["answers"] == {"mentoring": 4, "would_join_again": "unsure"} and not seen["free_text_open"]
    r = w.post(w.asker, f"/threads/{tid}/messages", {"body": "Tell me more?"})
    assert r.status_code == 409 and "not available yet" in r.json()["detail"]


def test_written_messages_when_switched_on(w, monkeypatch):  # noqa: F811
    _, tid = w.talk()
    monkeypatch.setenv("AGORA_LABREFS_FREE_TEXT", "1")
    alum = w.alums[0]
    w.ok(w.post(w.asker, f"/threads/{tid}/messages", {"body": "How was it?"}), 201)
    assert [m["body"] for m in w.ok(w.get(alum, f"/threads/{tid}"))["messages"]] == ["How was it?"]
    for bad in ("write to me@home.example", "see https://x.example", "call +1 514 555 0100", "ask @someone"):
        assert w.post(alum, f"/threads/{tid}/messages", {"body": bad}).status_code == 400
    w.ok(w.post(alum, f"/threads/{tid}/messages", {"body": "Mostly good."}), 201)
    mine = w.ok(w.get(alum, f"/threads/{tid}"))["messages"]
    assert [(m["mine"], m["waiting"]) for m in mine] == [(False, False), (True, True)]
    assert len(w.ok(w.get(w.asker, f"/threads/{tid}"))["messages"]) == 1
    w.later(hours=8)
    seen = w.ok(w.get(w.asker, f"/threads/{tid}"))["messages"]
    assert [m["role"] for m in seen] == ["candidate", "member"]


def test_labs_are_one_per_head_and_checked(w, make_user):  # noqa: F811
    u = make_user()
    again = w.ok(w.post(u, "/labs", {"name": "Other name", "pi_orcid": f"https://orcid.org/{HEAD}"}), 201)
    assert again == w.lab | {"open_for_questions": True}
    bad = HEAD[:-1] + ("0" if HEAD[-1] != "0" else "1")
    assert w.post(u, "/labs", {"name": "Lab", "pi_orcid": bad}).status_code == 400
    for domain in ("gmail.com", "not a domain", "https://uni.example/x"):
        assert w.post(u, "/labs", {"name": "Lab", "pi_orcid": iD(7), "institution_domain": domain}).status_code == 400
    assert w.ok(w.get(u, "/labs?q=%25")) == []  # wildcards are plain characters
    assert [x["name"] for x in w.ok(w.get(u, "/labs?q=university"))] == ["Head Lab"]


def test_only_checked_evidence_counts(w, make_user, db):  # noqa: F811
    me = iD(300)
    u = make_user("New", orcid=me)
    refused = {"detail": "could not verify this affiliation"}
    assert w.claim(u).json() == refused
    paper(db, u, me, HEAD, unverified=True, key="A")  # only claimed
    paper(db, u, HEAD, key="B")  # their own iD is not on the paper
    paper(db, u, me, HEAD, *[iD(1000 + i) for i in range(40)], key="C")  # a consortium
    r = w.claim(u)
    assert r.status_code == 400 and r.json() == refused
    assert w.claim(u, evidence="email_domain").status_code == 400  # an address shows the institution, not the lab
    assert w.claim(u, evidence="orcid_employment").json() == refused  # nothing found
    paper(db, u, me, HEAD, key="D")
    assert w.ok(w.claim(u), 201)["verified"]
    no_orcid = make_user("No iD")
    paper(db, no_orcid, me, HEAD, key="E")
    assert w.claim(no_orcid).json() == refused
    paper(db, w.head, HEAD, me, key="F")
    assert w.claim(w.head).json() == refused  # the head of the lab is not a former member
    for _ in range(10):
        r = w.claim(no_orcid)
    assert "tomorrow" in r.json()["detail"]  # failed attempts count too


def test_current_members_only_by_choice_and_choices_stick(w):  # noqa: F811
    cur = w.alum(50, status="current")
    aff = w.ok(w.get(cur, "/affiliations/me"))[0]
    assert aff["open_to_questions"] is False and aff["lab_name"] == "Head Lab"
    alum = w.alums[0]
    aid = w.ok(w.get(alum, "/affiliations/me"))[0]["id"]
    r = w.client.patch(f"{BASE}/affiliations/{aid}", json={"open_to_questions": False}, headers=auth(alum))
    assert r.json()["open_to_questions"] is False
    assert w.ok(w.claim(alum), 201)["open_to_questions"] is False  # checking again does not switch it back on
    w.ok(w.ask(), 201)
    assert w.ok(w.get(cur, "/inbox")) == [] == w.ok(w.get(alum, "/inbox"))
    assert len(w.ok(w.get(w.alums[1], "/inbox"))) == 1
    assert w.client.delete(f"{BASE}/affiliations/{aid}", headers=auth(w.alums[1])).status_code == 404
    w.ok(w.client.delete(f"{BASE}/affiliations/{aid}", headers=auth(alum)))
    assert w.ok(w.get(alum, "/affiliations/me")) == []


def test_who_may_ask(w, make_user, db):  # noqa: F811
    def why(user):
        a = w.ok(w.get(user, f"/labs/{w.lab['id']}/availability"))
        r = w.ask(user)
        assert r.status_code == (201 if a["inquiry_allowed"] else 409)
        assert a["inquiry_allowed"] or r.json()["detail"] == a["reason"]
        return a["reason"]

    assert "connected to this lab" in why(w.head)
    assert "connected to this lab" in why(w.alums[0])
    close = make_user("Works with the head", orcid=iD(400), created_at=utcnow() - timedelta(days=60))
    paper(db, close, iD(400), HEAD)
    assert "connected to this lab" in why(close)
    assert "7 days" in why(make_user("Made today"))
    assert w.post(w.asker, "/inquiries", {"lab_id": w.lab["id"]}).status_code == 400  # must have read how it works
    assert why(w.asker) == ""
    inq = w.ok(w.get(w.asker, "/inquiries"))[0]["id"]
    w.ok(w.post(w.asker, f"/inquiries/{inq}/close"))
    assert "90 days" in why(w.asker)  # closing does not allow asking again to compare


def test_answered_once_and_ended_by_either(w):  # noqa: F811
    w.ok(w.ask(), 201)
    alum = w.alums[0]
    inv = w.ok(w.get(alum, "/inbox"))[0]["invite_id"]
    path = f"/invites/{inv}/respond"
    assert w.post(alum, path, {"accept": True}).status_code == 400  # advice on staying anonymous first
    assert w.post(w.alums[1], path, {"accept": True, "understood": True}).status_code == 404
    tid = w.ok(w.post(alum, path, {"accept": True, "understood": True}))["thread_id"]
    assert w.post(alum, path, {"accept": True, "understood": True}).status_code == 404
    assert [t["id"] for t in w.ok(w.get(alum, "/threads"))] == [tid]
    w.ok(w.post(alum, f"/threads/{tid}/end"))
    assert w.post(alum, f"/threads/{tid}/answers", ANSWERS).status_code == 409
    w.later(days=3)
    assert w.ok(w.get(w.asker, "/inquiries"))[0]["threads"] == []  # ended before anything was passed on


def test_export_and_deletion(w, db, monkeypatch):  # noqa: F811
    monkeypatch.setenv("AGORA_LABREFS_FREE_TEXT", "1")
    _, tid = w.talk()
    alum = w.alums[0]
    w.ok(w.post(alum, f"/threads/{tid}/messages", {"body": "mine"}), 201)
    w.ok(w.post(w.asker, f"/threads/{tid}/messages", {"body": "theirs"}), 201)
    out = api.export_user_data(db, alum.id)
    assert out["affiliations"] and [m["body"] for m in out["threads"][0]["my_messages"]] == ["mine"]
    events.publish(db, "user.deleted", {"user_id": alum.id})
    db.commit()
    assert not any(api.export_user_data(db, alum.id).values())
    assert [m.body for m in db.query(Message)] == ["theirs"]
    events.publish(db, "user.deleted", {"user_id": w.asker.id})
    db.commit()
    assert not any(api.export_user_data(db, w.asker.id).values())
    assert not db.query(Inquiry).count() and not db.query(Invite).count() and not db.query(Thread).count()
    assert db.get(Lab, w.lab["id"]).created_by == ""


def test_old_conversations_are_forgotten_but_reported_ones_wait(w, db):  # noqa: F811
    _, _tid = w.talk()
    w.later(days=80)
    assert db.query(Thread).count() == 0 and db.query(Inquiry).count() == 1  # still blocks asking again
    w.later(days=100)
    assert db.query(Inquiry).count() == 0 and db.query(Invite).count() == 0


def test_a_reported_conversation_is_kept_longer(w, db):  # noqa: F811
    _, tid = w.talk()
    w.ok(w.post(w.asker, f"/threads/{tid}/report", {"reason": "harassment"}))
    w.later(days=100)
    assert db.query(Thread).count() == 1
    w.later(days=200)
    assert db.query(Thread).count() == 0


def test_evidence_is_looked_at_again(w, db):  # noqa: F811
    from agora.modules.integrations.models import IntegrationWork

    db.query(IntegrationWork).filter_by(user_id=w.alums[0].id).delete()
    db.commit()
    from agora.modules.labrefs.models import Affiliation

    for a in db.query(Affiliation):
        a.verified_at = utcnow() - timedelta(days=40)
    db.commit()
    w.later(hours=1)
    assert [a["verified"] for a in w.ok(w.get(w.alums[0], "/affiliations/me"))] == [False]
    assert [a["verified"] for a in w.ok(w.get(w.alums[1], "/affiliations/me"))] == [True]


def _in(monkeypatch, **delta):
    """Time passes, and no job runs: that is what happens while the feature is switched off."""
    from agora.modules.labrefs import conversations

    monkeypatch.setattr(conversations, "utcnow", lambda: utcnow() + timedelta(**delta))


def test_what_was_taken_back_is_gone_at_its_time_without_the_job(w, db, monkeypatch):  # noqa: F811
    alum = w.alums[0]
    _, tid = w.talk()
    w.ok(w.post(alum, f"/threads/{tid}/end", {"take_back": True}))
    _in(monkeypatch, hours=61)
    assert w.ok(w.get(w.asker, "/inquiries"))[0]["threads"][0]["status"] == "closed"
    seen = w.ok(w.get(w.asker, f"/threads/{tid}"))
    assert seen["taken_back"] and seen["answers"] is None


def test_old_conversations_are_not_shown_without_the_job(w, db, monkeypatch):  # noqa: F811
    from agora.modules.labrefs import staff

    _, tid = w.talk()
    _in(monkeypatch, days=80)
    for who in (w.asker, w.alums[0]):
        assert w.get(who, f"/threads/{tid}").status_code == 404
        assert not api.export_user_data(db, who.id)["threads"]
    assert w.ok(w.get(w.alums[0], "/threads")) == [] and w.ok(w.get(w.asker, "/inquiries"))[0]["threads"] == []
    _in(monkeypatch)
    w.ok(w.post(w.asker, f"/threads/{tid}/report", {"reason": "harassment"}))
    _in(monkeypatch, days=80)
    assert w.get(w.asker, f"/threads/{tid}").status_code == 200  # staff still look into it
    monkeypatch.setattr(staff, "utcnow", lambda: utcnow() + timedelta(days=200))
    assert staff.reported(db) == []


def test_old_conversations_are_erased_while_the_feature_is_off(w, db, monkeypatch):  # noqa: F811
    w.talk()
    monkeypatch.setenv("AGORA_FLAG_LABREFS", "0")
    w.later(days=80)
    assert db.query(Thread).count() == 0


def test_export_and_deletion_work_while_the_module_is_switched_off(w, db, monkeypatch):  # noqa: F811
    """Switched off, every function found in api.py is refused but these two, also one it only borrowed (release_gate)."""
    import inspect

    from agora.core import release, release_gate

    w.talk()
    alum = w.alums[0]
    monkeypatch.setattr(release, "is_running", lambda module: module != "labrefs")
    for name, fn in list(vars(api).items()):
        if inspect.isfunction(fn) and release.module_of(fn) == "labrefs" and not release_gate._exempt("labrefs", name):
            monkeypatch.setattr(api, name, release_gate._wrap("labrefs", fn))
    assert api.export_user_data(db, alum.id)["threads"]
    api.delete_user_data(db, alum.id)
    assert not any(api.export_user_data(db, alum.id).values())
