"""A group interview ends exactly like the join request it came from: the request is answered with the decision, the
decline starts the usual wait, one interview is open at a time, and the answer to "start" carries the chat link."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from agora.core import groups
from agora.modules.groups.models import GroupJoinRequest
from agora.modules.moderation.models import Block
from agora.modules.notifications.models import NotificationItem
from agora.modules.requests.models import Interview
from tests.conftest import auth

GI = "/v1/requests/group-interviews"


@pytest.fixture
def lab(client, db, make_user):
    admin, mate, new = make_user("Admin"), make_user("Mate"), make_user("New")
    g = groups.create_group(db, "Lab", admin.id, [mate.id])
    db.commit()
    r = client.post(f"/v1/groups/{g.id}/join-requests", json={"note": "hello"}, headers=auth(new))
    assert r.status_code == 201, r.text
    return admin, mate, new, g


def _start(client, lab, who=None):
    admin, _m, new, g = lab
    return client.post(GI, json={"group_id": g.id, "newcomer_id": new.id}, headers=auth(who or admin))


def _decide(client, lab, iid, admit):
    return client.post(f"{GI}/{iid}/decide", json={"admit": admit}, headers=auth(lab[0]))


def _request(db, lab) -> GroupJoinRequest:
    db.expire_all()
    return db.scalars(select(GroupJoinRequest).where(GroupJoinRequest.group_id == lab[3].id)).one()


def _notices(db, user) -> list[str]:
    return [n for n in db.scalars(select(NotificationItem.kind).where(NotificationItem.user_id == user.id))
            if n in ("group_interview_decision", "group_join_approved")]


@pytest.mark.parametrize("admit", [True, False])
def test_the_decision_answers_the_open_join_request(client, db, lab, admit):
    admin, _m, new, g = lab
    iid = _start(client, lab).json()["id"]
    assert _decide(client, lab, iid, admit).status_code == 200
    req = _request(db, lab)
    assert (req.status, req.decided_by) == ("approved" if admit else "declined", admin.id)
    assert client.get(f"/v1/groups/{g.id}/join-requests", headers=auth(admin)).json() == []
    assert groups.is_member(db, g.id, new.id) is admit
    assert _notices(db, new) == ["group_interview_decision"]  # told once, not twice
    again = client.post(f"/v1/groups/{g.id}/join-requests", json={"note": ""}, headers=auth(new))
    assert again.status_code == 409 and ("ask again later" in again.text) is not admit


def test_a_refused_admission_changes_nothing(client, db, lab):
    _a, mate, new, g = lab
    iid = _start(client, lab).json()["id"]
    db.add(Block(blocker_id=mate.id, blocked_id=new.id))
    db.commit()
    assert _decide(client, lab, iid, True).status_code == 403
    assert _request(db, lab).status == "pending" and db.get(Interview, iid).decision is None
    assert _notices(db, new) == [] and not groups.is_member(db, g.id, new.id)
    assert _decide(client, lab, iid, False).status_code == 200  # saying no still works


def test_starting_twice_returns_the_open_interview_and_makes_no_second_channel(client, db, lab, chat):
    first = _start(client, lab)
    channels = [g.id for g in db.scalars(select(groups.Group).where(groups.Group.kind == "interview"))]
    second = _start(client, lab)
    assert first.status_code == second.status_code == 201
    assert second.json()["id"] == first.json()["id"]
    db.expire_all()
    assert [g.id for g in db.scalars(select(groups.Group).where(groups.Group.kind == "interview"))] == channels
    assert len(channels) == 1
    # once it is decided, a later request can be interviewed again
    _decide(client, lab, first.json()["id"], False)
    third = _start(client, lab)
    assert third.status_code == 201 and third.json()["id"] != first.json()["id"]


def test_an_admin_who_is_not_in_the_open_interview_is_told_it_is_open(client, db, lab, make_user):
    _start(client, lab)
    late = make_user("Late")
    groups.add_member(db, lab[3].id, late.id, role="admin")
    db.commit()
    r = _start(client, lab, late)
    assert r.status_code == 409 and "already open" in r.text


def test_the_answer_carries_the_chat_link(client, db, lab):
    body = _start(client, lab).json()
    assert body["conversation_id"]
    iv = db.get(Interview, body["id"])
    assert body["conversation_id"] == db.get(groups.Group, iv.interview_group_id).zulip_channel_id
    listed = client.get("/v1/requests/interviews", headers=auth(lab[0])).json()
    assert [x["conversation_id"] for x in listed] == [body["conversation_id"]]


def test_without_the_chat_engine_the_interview_still_opens(client, db, lab, chat, monkeypatch):
    def down(*_a, **_k):
        raise RuntimeError("engine down")

    monkeypatch.setattr(chat, "create_private_channel", down, raising=False)
    monkeypatch.setattr(chat, "ensure_private_channel", down, raising=False)
    r = _start(client, lab)
    assert r.status_code == 201 and r.json()["conversation_id"] is None


@pytest.mark.parametrize("change", ["archived", "full"])
def test_no_interview_for_a_group_that_cannot_admit(client, db, lab, change):
    g = db.get(groups.Group, lab[3].id)
    if change == "archived":
        g.status = "archived"
    else:
        g.meta = {"max_members": 2}
    db.commit()
    assert _start(client, lab).status_code == 409


def test_invited_people_take_part_only_after_they_accept(client, db, make_user):
    """Pen test 3: everyone invited was listed as a participant, so they had the video call before saying yes."""
    admin, mate, new = make_user("Admin"), make_user("Mate"), make_user("New")
    g = groups.create_group(db, "Lab", admin.id, [mate.id])
    db.commit()
    iid = client.post(GI, json={"group_id": g.id, "newcomer_id": new.id}, headers=auth(admin)).json()["id"]
    assert set(db.get(Interview, iid).participant_ids) == {admin.id, mate.id}

    def sees(who) -> tuple[bool, int]:
        listed = client.get("/v1/requests/interviews", headers=auth(who)).json()
        return iid in {i["id"] for i in listed}, client.get(f"/v1/meet/interview/{iid}", headers=auth(who)).status_code

    assert sees(new) == (False, 404) and sees(mate)[0]
    assert client.post(f"/v1/requests/interviews/{iid}/rate", json={"good_fit": True}, headers=auth(new)).status_code == 404
    inv = client.get("/v1/groups/invites/mine", headers=auth(new)).json()[0]
    assert client.post(f"/v1/groups/invites/{inv['id']}/accept", headers=auth(new)).status_code == 200
    db.expire_all()
    assert sees(new)[0] and sees(new)[1] != 404
    assert db.get(Interview, iid).participant_ids.count(new.id) == 1


def test_an_older_interview_that_listed_the_invited_gives_them_no_call(client, db, make_user):
    admin, new = make_user("Admin"), make_user("New")
    g = groups.create_group(db, "Lab", admin.id, [])
    db.commit()
    iid = client.post(GI, json={"group_id": g.id, "newcomer_id": new.id}, headers=auth(admin)).json()["id"]
    iv = db.get(Interview, iid)
    iv.participant_ids = [*iv.participant_ids, new.id]
    db.commit()
    assert client.get(f"/v1/meet/interview/{iid}", headers=auth(new)).status_code == 404
