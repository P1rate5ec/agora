"""Attacks on the people who answer: finding out who they are, that they answered, or that there are only a few."""
from __future__ import annotations

import json
from datetime import timedelta

from agora.core.ids import utcnow
from agora.core.models import EventLog
from agora.modules.labrefs import pool
from agora.modules.labrefs.models import Affiliation, Barred, Lab, Thread
from agora.modules.notifications.models import NotificationItem
from tests.conftest import auth

from .lab import ANSWERS, BASE, HEAD, _flag, iD, paper, w  # noqa: F401


def _pen(db, user, name):
    from agora.modules.profile.models import Persona

    p = Persona(user_id=user.id, pen_name=name, enabled=True, show_badges=[])
    db.add(p)
    db.commit()
    return p


def _available(w, user=None):  # noqa: F811
    return w.ok(w.get(user or w.asker, f"/labs/{w.lab['id']}/availability"))["inquiry_allowed"]


def test_nothing_identifying_on_either_side(w, db, monkeypatch):  # noqa: F811
    monkeypatch.setenv("AGORA_LABREFS_FREE_TEXT", "1")
    alum = w.alums[0]
    pens = [_pen(db, alum, "KnownPenName"), _pen(db, w.asker, "AskerPenName")]
    inq, tid = w.talk()
    w.ok(w.post(alum, f"/threads/{tid}/messages", {"body": "a"}), 201)
    w.later(days=4)
    seen = json.dumps([w.ok(w.get(w.asker, p)) for p in ("/inquiries", f"/inquiries/{inq}", f"/threads/{tid}", "/labs", "/threads",
                                                         "/inbox", f"/labs/{w.lab['id']}/availability")])
    invite = db.query(Thread).one()
    for secret in [x for a in w.alums for x in (a.id, a.email, a.display_name, a.orcid)] + [
            HEAD, w.head.id, pens[0].id, "KnownPenName", "coauthorship", invite.member_id, "now.example"]:
        assert secret not in seen
    back = json.dumps([w.ok(w.get(alum, p)) for p in ("/inbox", "/threads", f"/threads/{tid}")])
    for secret in (w.asker.id, w.asker.email, w.asker.display_name, "AskerPenName", inq):
        assert secret not in back
    other = json.dumps([w.ok(w.get(w.alums[1], p)) for p in ("/inbox", "/threads")])
    assert tid not in other  # the other people asked learn nothing


def test_notifications_and_events_say_nothing(w, db):  # noqa: F811
    _inq, _tid = w.talk()
    rows = db.query(NotificationItem).filter(NotificationItem.kind.like("labrefs%")).all()
    assert {r.user_id for r in rows} == {a.id for a in w.alums} | {w.asker.id}
    assert len({(r.kind, r.title, r.body, json.dumps(r.data)) for r in rows}) == 1  # the same for asker and asked
    assert "lab" not in rows[0].title.lower() and rows[0].data == {"link": "/references"}
    assert all(e.payload == {} for e in db.query(EventLog).filter(EventLog.type.like("labrefs.%")))


def test_timing_is_hidden(w, db):  # noqa: F811
    w.ok(w.ask(), 201)
    alum = w.alums[0]
    tid = w.accept(alum)
    w.ok(w.post(alum, f"/threads/{tid}/answers", ANSWERS))
    hidden = w.get(w.asker, f"/threads/{tid}")
    assert hidden.status_code == 404 and hidden.json() == w.get(w.asker, "/threads/nope").json()
    w.later(hours=11)
    assert w.ok(w.get(w.asker, "/inquiries"))[0]["threads"] == []
    t = db.query(Thread).one()
    assert t.release_at.hour == 12 and t.release_at.minute == t.release_at.second == 0
    w.later(days=3)
    seen = w.ok(w.get(w.asker, f"/threads/{tid}"))
    assert "T" not in seen["ends_on"] and "created_at" not in json.dumps(seen) and "release" not in json.dumps(seen)


def test_the_published_yes_or_no_does_not_move_when_somebody_leaves(w, db):  # noqa: F811
    assert _available(w)
    for a in w.alums[:3]:
        w.drop(a)
    assert _available(w)  # still the weekly answer
    r = w.ask()
    assert r.status_code == 201 and r.json()["threads"] == []  # looks like any inquiry nobody answered yet
    assert w.ok(w.get(w.alums[3], "/inbox")) == []  # but the one person left is not asked
    w.publish()
    assert not _available(w, w.make_user(created_at=utcnow() - timedelta(days=60)))


def test_blocks_are_no_oracle(w, db):  # noqa: F811
    from agora.modules.moderation import service as mod

    for a in w.alums[:3]:
        mod.block(db, w.asker.id, a.id)
    db.commit()
    assert _available(w)  # blocking people one by one to see when the lab closes shows nothing
    w.ok(w.ask(), 201)  # nor does asking after blocking all but one: they are asked all the same
    assert all(len(w.ok(w.get(a, "/inbox"))) == 1 for a in w.alums)


def test_nobody_is_asked_by_somebody_they_blocked(w, db):  # noqa: F811
    from agora.modules.moderation import service as mod

    mod.block(db, w.alums[0].id, w.asker.id)
    db.commit()
    w.ok(w.ask(), 201)
    assert [len(w.ok(w.get(a, "/inbox"))) for a in w.alums] == [0, 1, 1, 1]


def test_one_person_with_several_accounts_counts_once(w, db):  # noqa: F811
    for a in w.alums[1:]:
        a.orcid = w.alums[0].orcid
    db.commit()
    lab = db.get(Lab, w.lab["id"])
    assert len(pool.willing(db, lab)) == 1 and pool.to_ask(db, lab, w.asker.id) == []


def test_banned_people_and_the_head_are_not_in_the_pool(w, db):  # noqa: F811
    db.add(Affiliation(lab_id=w.lab["id"], user_id=w.head.id, evidence="coauthorship", verified_at=utcnow()))
    w.alums[0].status = "banned"
    db.query(Affiliation).filter_by(user_id=w.alums[1].id).one().verified_at = None  # evidence no longer holds
    db.commit()
    assert set(pool.willing(db, db.get(Lab, w.lab["id"]))) == {a.id for a in w.alums[2:]}


def test_blocking_the_right_person_changes_nothing(w, db, monkeypatch):  # noqa: F811
    """While the ask, the yes, the answers or a message wait: a pause the asker can cause names who it is."""
    from agora.modules.moderation import service as mod

    monkeypatch.setenv("AGORA_LABREFS_FREE_TEXT", "1")
    alum = w.alums[0]
    inq = w.ok(w.ask(), 201)["id"]
    mod.block(db, w.asker.id, alum.id)
    db.commit()
    tid = w.accept(alum)
    w.ok(w.post(alum, f"/threads/{tid}/answers", ANSWERS))
    w.later(days=3)
    assert w.ok(w.get(w.asker, f"/inquiries/{inq}"))["threads"][0]["answered"]
    w.ok(w.post(w.asker, f"/threads/{tid}/messages", {"body": "hello?"}), 201)
    w.ok(w.post(alum, f"/threads/{tid}/messages", {"body": "reply"}), 201)
    w.later(days=1)
    assert [m["body"] for m in w.ok(w.get(alum, f"/threads/{tid}"))["messages"]] == ["hello?", "reply"]
    assert [m["body"] for m in w.ok(w.get(w.asker, f"/threads/{tid}"))["messages"]] == ["hello?", "reply"]


def test_the_order_of_messages_does_not_say_when_they_were_written(w, db, monkeypatch):  # noqa: F811
    from agora.modules.labrefs.models import Message

    monkeypatch.setenv("AGORA_LABREFS_FREE_TEXT", "1")
    alum = w.alums[0]
    _, tid = w.talk()
    w.ok(w.post(w.asker, f"/threads/{tid}/messages", {"body": "one"}), 201)
    w.ok(w.post(alum, f"/threads/{tid}/messages", {"body": "written between"}), 201)
    w.ok(w.post(w.asker, f"/threads/{tid}/messages", {"body": "two"}), 201)
    w.later(days=1)
    assert db.query(Message).filter_by(released=False).count() == 0
    assert [m["body"] for m in w.ok(w.get(w.asker, f"/threads/{tid}"))["messages"]] == ["one", "two", "written between"]
    assert [m["body"] for m in w.ok(w.get(alum, f"/threads/{tid}"))["messages"]] == ["one", "written between", "two"]


def test_a_ban_in_the_middle_is_silent(w, db, monkeypatch):  # noqa: F811

    monkeypatch.setenv("AGORA_LABREFS_FREE_TEXT", "1")
    _, tid = w.talk()
    db.add(Barred(user_id=w.asker.id))
    db.commit()
    w.ok(w.post(w.asker, f"/threads/{tid}/messages", {"body": "hello?"}), 201)  # nothing tells the asker
    assert w.ok(w.get(w.asker, f"/threads/{tid}"))["status"] == "open"
    assert w.ok(w.get(w.alums[0], f"/threads/{tid}"))["messages"] == []
    w.ok(w.post(w.alums[0], f"/threads/{tid}/messages", {"body": "reply"}), 201)
    w.later(days=1)
    assert len(w.ok(w.get(w.asker, f"/threads/{tid}"))["messages"]) == 1


def test_taking_back_looks_like_a_deleted_account(w, db, make_user):  # noqa: F811
    from agora.core import events

    _, first = w.talk()
    before = w.ok(w.get(w.asker, f"/threads/{first}"))
    w.ok(w.post(w.alums[0], f"/threads/{first}/end", {"take_back": True}))
    assert w.get(w.alums[0], f"/threads/{first}").status_code == 404 and w.ok(w.get(w.alums[0], "/threads")) == []
    assert w.ok(w.get(w.asker, f"/threads/{first}")) == before  # not at once: a profile may have vanished just now
    w.later(hours=61)
    a = w.ok(w.get(w.asker, f"/threads/{first}"))
    asker2 = make_user("Second", created_at=utcnow() - timedelta(days=60))
    w.asker = asker2
    _, second = w.talk(w.alums[1])
    events.publish(db, "user.deleted", {"user_id": w.alums[1].id})
    db.commit()
    assert w.ok(w.get(asker2, f"/threads/{second}"))["status"] == "open"
    w.later(hours=61)
    b = w.ok(w.get(asker2, f"/threads/{second}"))
    vary = {"id", "you", "your_name", "title", "counterpart"}
    assert {k: v for k, v in a.items() if k not in vary} == {k: v for k, v in b.items() if k not in vary}
    assert a["taken_back"] and a["answers"] is None and a["status"] == "closed"


def test_the_member_leaving_shows_later_and_nothing_more_is_passed_on(w, db, monkeypatch):  # noqa: F811
    monkeypatch.setenv("AGORA_LABREFS_FREE_TEXT", "1")
    alum = w.alums[0]
    _, tid = w.talk()
    w.ok(w.post(alum, f"/threads/{tid}/messages", {"body": "not yet passed on"}), 201)
    w.ok(w.post(alum, f"/threads/{tid}/report", {"reason": "spam", "close": True}))
    assert w.ok(w.get(alum, f"/threads/{tid}"))["status"] == w.ok(w.get(alum, "/threads"))[0]["status"] == "closed"
    assert w.post(alum, f"/threads/{tid}/messages", {"body": "x"}).status_code == 409
    assert w.ok(w.get(w.asker, f"/threads/{tid}"))["status"] == "open"
    w.ok(w.post(w.asker, f"/threads/{tid}/messages", {"body": "still there?"}), 201)
    w.later(hours=11)
    seen = w.ok(w.get(w.asker, f"/threads/{tid}"))
    assert seen["status"] == "open" and [m["body"] for m in seen["messages"]] == ["still there?"]
    monkeypatch.setenv("AGORA_FLAG_LABREFS", "0")
    w.later(hours=61)  # also while the feature is off
    monkeypatch.setenv("AGORA_FLAG_LABREFS", "1")
    seen = w.ok(w.get(w.asker, f"/threads/{tid}"))
    assert seen["status"] == "closed" and seen["answers"] and not seen["taken_back"]
    assert [m["body"] for m in w.ok(w.get(alum, f"/threads/{tid}"))["messages"]] == []


def test_same_answer_for_missing_and_not_yours(w, db, make_user):  # noqa: F811
    inq, tid = w.talk()
    inv = db.query(Affiliation).first().id
    stranger = make_user()
    for path, body in [(f"/threads/{tid}", None), (f"/inquiries/{inq}", None), (f"/threads/{tid}/report", {"reason": "x"}),
                       (f"/threads/{tid}/answers", ANSWERS), (f"/threads/{tid}/end", {}), (f"/inquiries/{inq}/close", {})]:
        for p in (path, path.replace(tid, "nope").replace(inq, "nope")):
            r = w.get(stranger, p) if body is None else w.post(stranger, p, body)
            assert r.status_code == 404 and r.json() == {"detail": "not found"}, p
    r = w.client.patch(f"{BASE}/affiliations/{inv}", json={"open_to_questions": True}, headers=auth(stranger))
    assert r.status_code == 404


def test_the_person_asked_is_told_what_agora_could_check(w, db, make_user):  # noqa: F811
    near = make_user("Near", email="x@dept.lab.example", orcid=iD(500), created_at=utcnow() - timedelta(days=60))
    w.ok(w.ask(near), 201)
    asked = w.ok(w.get(w.alums[0], "/inbox"))[0]["candidate"]
    assert asked["same_institution"] is True and asked["orcid_confirmed"] is True and set(asked) == {
        "pen_name", "same_institution", "orcid_confirmed"}


def test_fresh_names_every_time(w, make_user):  # noqa: F811
    from agora.modules.labrefs import names

    assert len(names.FIRST) * len(names.SECOND) > 2000 and len(set(names.FIRST)) == len(names.FIRST)
    assert len({names.one_off() for _ in range(50)}) > 30


def test_staff_see_reported_conversations_without_identities(w, db):  # noqa: F811
    from agora.modules.moderation.models import Report
    from agora.modules.staffaudit.models import StaffAccess

    _, tid = w.talk()
    staff = w.make_user("Staff")
    h = auth(staff, "moderator")
    url = f"{BASE}/admin/threads/{tid}"
    q = {"reason": "checking a report from a member"}
    assert w.client.get(url, params=q, headers=h).status_code == 404  # nobody reported it
    w.ok(w.post(w.alums[0], f"/threads/{tid}/report", {"reason": "harassment", "details": "It got nasty."}))
    rep = db.query(Report).one()
    ids = (w.asker.id, w.alums[0].id, w.asker.display_name, w.alums[0].display_name)
    assert rep.reason == "harassment" and "It got nasty." in rep.details
    seen = [json.dumps({c.name: str(getattr(rep, c.name)) for c in Report.__table__.columns})]
    assert w.client.get(url, params=q, headers=auth(w.asker)).status_code == 403
    assert w.client.get(url, headers=h).status_code == 422  # a reason is needed
    seen += [w.client.get(f"{BASE}/admin/threads", headers=h).text, w.client.get(url, params=q, headers=h).text]
    log = db.query(StaffAccess).filter(StaffAccess.action.like("labrefs.%")).all()
    seen.append(json.dumps([[r.resource_id, r.subject_user_ids, r.reason] for r in log]))
    # opening the list and reading one conversation are both logged, neither names anybody
    assert [r.action for r in log] == ["labrefs.report_queue", "labrefs.read_reported"] and not any(i in s for i in ids for s in seen)
    r = w.client.post(f"{url}/close", json={"reason": "abusive questions", "bar": "candidate"}, headers=h)
    assert r.json() == {"status": "closed"}
    assert w.ok(w.get(w.asker, f"/threads/{tid}"))["status"] == "closed"
    assert "not available for your account" in w.ask().json()["detail"]


def test_staff_can_take_a_lab_down_and_see_only_blurred_counts(w, db):  # noqa: F811
    w.talk()
    h = auth(w.make_user("Staff"), "moderator")
    out = w.client.get(f"{BASE}/admin/outcomes", headers=h).json()
    assert out["verified_people"] == 4 and out["inquiries"] == "fewer than 3" and out["reported"] == 0
    r = w.client.post(f"{BASE}/admin/labs/{w.lab['id']}/hide", json={"hidden": True, "reason": "asked by the lab"}, headers=h)
    assert r.json() == {"hidden": True}
    assert w.ok(w.get(w.asker, "/labs")) == [] and w.get(w.asker, f"/labs/{w.lab['id']}").status_code == 404
    assert w.ok(w.get(w.asker, "/inquiries"))[0]["status"] == "closed"
    assert w.post(w.asker, "/labs", {"name": "Again", "pi_orcid": HEAD}).status_code == 400
