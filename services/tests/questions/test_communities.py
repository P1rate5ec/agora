"""Communities (a/<slug>): the founder 2026-12-10, like Reddit, each with admins, every one approved by Agora staff first."""
from __future__ import annotations

from sqlalchemy import select

from agora.core.models import EventLog
from tests.conftest import auth
from tests.questions.helpers import BASE, answer, ask, get, listing, notes, set_fields, teen

C = f"{BASE}/communities"


def staff(make_user):
    return make_user("Staff")


def request(client, user, slug="kelp-lab", expect=201, **kw):
    # A name belongs to one community, so each address gets its own.
    body = {"slug": slug, "name": kw.pop("name", "Kelp lab" if slug == "kelp-lab" else f"Kelp lab {slug!a}"), "description": "Growing kelp indoors", **kw}
    r = client.post(C, json=body, headers=auth(user))
    assert r.status_code == expect, r.text
    return r.json()


def review(client, mod, slug="kelp-lab", approve=True, expect=200):
    r = client.post(f"{BASE}/staff/communities/{slug}/review", json={"approve": approve, "note": "Looks good"},
                    headers=auth(mod, "moderator"))
    assert r.status_code == expect, r.text
    return r.json()


def live(client, make_user, slug="kelp-lab"):
    owner, mod = make_user("Owner"), staff(make_user)
    request(client, owner, slug)
    review(client, mod, slug)
    return owner, mod


def join(client, user, slug="kelp-lab", on=True):
    r = client.put(f"{C}/{slug}/join", json={"on": on}, headers=auth(user))
    assert r.status_code == 200, r.text
    return r.json()


def test_request_then_staff_approval(client, db, make_user):
    owner, other, mod = make_user(), make_user(), staff(make_user)
    c = request(client, owner)
    assert (c["status"], c["role"], c["members"]) == ("pending", "owner", 0)
    # Pending: only the requester (and staff) can see it; nobody can join or post in it yet.
    assert client.get(f"{C}/kelp-lab", headers=auth(other)).status_code == 404
    assert client.put(f"{C}/kelp-lab/join", json={"on": True}, headers=auth(other)).status_code == 404
    ask(client, owner, community="kelp-lab", expect=404)
    assert [x["slug"] for x in client.get(C, headers=auth(owner)).json()["home"]] == ["kelp-lab"]
    assert "kelp-lab" not in str(client.get(C, headers=auth(other)).json())
    # Members can't approve their own; staff see the queue and approve.
    assert client.post(f"{BASE}/staff/communities/kelp-lab/review", json={"approve": True},
                       headers=auth(owner)).status_code == 403
    queue = client.get(f"{BASE}/staff/communities", headers=auth(mod, "moderator")).json()["items"]
    assert [q["slug"] for q in queue] == ["kelp-lab"]
    assert review(client, mod)["status"] == "approved"
    assert any(n.kind == "questions.community" for n in notes(db, owner))
    got = client.get(f"{C}/kelp-lab", headers=auth(other)).json()
    assert (got["status"], got["members"], got["role"], got["joined"]) == ("approved", 1, None, False)
    assert "admins" not in got  # only admins see the admin list
    assert client.get(f"{BASE}/staff/communities", headers=auth(mod, "moderator")).json()["items"] == []


def test_rejected_request_and_name_rules(client, db, make_user):
    owner, mod = make_user(), staff(make_user)
    request(client, owner, slug="Bad Slug!", expect=400)
    request(client, owner, slug="agora", expect=400)
    request(client, owner, slug="ab", expect=422)
    request(client, owner, slug="x-ray-lab")
    request(client, make_user(), slug="x-ray-lab", expect=409)
    review(client, mod, "x-ray-lab", approve=False)
    mine = client.get(C, headers=auth(owner)).json()["home"]
    assert [(m["slug"], m["status"], m["review_note"]) for m in mine] == [("x-ray-lab", "rejected", "Looks good")]
    request(client, owner, slug="lab-two")
    request(client, owner, slug="lab-three")
    request(client, owner, slug="lab-four")
    request(client, owner, slug="lab-five", expect=400)  # three waiting for review at most


def test_join_post_and_home(client, db, make_user):
    live(client, make_user)
    me, asker = make_user(), make_user()
    set_fields(db, me, ["Chemistry"])
    chem = ask(client, asker, title="Which catalyst for room temperature ammonia?", fields=["Chemistry"])
    kelp = ask(client, asker, title="Kelp bleaching in tanks, any fixes?", community="kelp-lab")
    assert kelp["community"] == {"slug": "kelp-lab", "name": "Kelp lab"}
    assert kelp["communities"] == [{"slug": "kelp-lab", "name": "Kelp lab"}]
    assert [x["id"] for x in listing(client, me, scope="home")] == [chem["id"]]
    assert join(client, me) == {"slug": "kelp-lab", "joined": True, "members": 2}
    assert {x["id"] for x in listing(client, me, scope="home")} == {chem["id"], kelp["id"]}
    assert [x["id"] for x in listing(client, me, c="kelp-lab")] == [kelp["id"]]
    c = client.get(C, headers=auth(me)).json()
    assert [(x["slug"], x["joined"], x["questions"]) for x in c["home"]] == [("kelp-lab", True, 1)]
    assert [x["slug"] for x in c["fields"]] == ["chemistry"]
    join(client, me, on=False)
    assert [x["id"] for x in listing(client, me, scope="home")] == [chem["id"]]
    assert client.get(BASE, params={"c": "nope"}, headers=auth(me)).status_code == 404


def test_admins_moderate_and_cannot_undo_staff(client, db, make_user):
    owner, mod = live(client, make_user)
    helper, writer, outsider = make_user("Helper"), make_user("Writer"), make_user()
    q = ask(client, writer, title="Does kelp need iodine every week?", community="kelp-lab")
    a = answer(client, outsider, q["id"])["post_id"]
    # Only joined members can become admins.
    r = client.post(f"{C}/kelp-lab/admins", json={"user_id": helper.id}, headers=auth(owner))
    assert r.status_code == 400
    join(client, helper)
    r = client.post(f"{C}/kelp-lab/admins", json={"user_id": helper.id}, headers=auth(owner))
    assert {x["user_id"] for x in r.json()["admins"]} == {owner.id, helper.id}
    assert get(client, helper, q["id"])["can"]["moderate"] is True
    assert get(client, outsider, q["id"])["can"]["moderate"] is False
    assert client.post(f"{C}/kelp-lab/moderate", json={"kind": "post", "target_id": a, "reason": "spam"},
                       headers=auth(outsider)).status_code == 403
    r = client.post(f"{C}/kelp-lab/moderate", json={"kind": "post", "target_id": a, "reason": "off topic"},
                    headers=auth(helper))
    assert r.status_code == 200 and "author_id" not in r.json()
    assert get(client, writer, q["id"])["answers"] == []
    seen = get(client, helper, q["id"])["answers"][0]  # admins still see what they removed, to restore it
    assert seen["status"] == "removed" and seen["body"] and seen["can"]["moderate"] is True
    removed = get(client, outsider, q["id"])["answers"][0]
    assert removed["status"] == "removed" and "a/kelp-lab admins" in removed["removed_reason"]
    client.post(f"{C}/kelp-lab/moderate", json={"kind": "post", "target_id": a, "removed": False},
                headers=auth(helper))
    assert len(get(client, writer, q["id"])["answers"]) == 1
    # Staff removal can't be undone by community admins.
    client.post(f"{BASE}/staff/question/{q['id']}", json={"removed": True, "reason": "direct incitement to violence"},
                headers=auth(mod, "moderator"))
    r = client.post(f"{C}/kelp-lab/moderate", json={"kind": "question", "target_id": q["id"], "removed": False},
                    headers=auth(owner))
    assert r.status_code == 403
    get(client, owner, q["id"], expect=404)  # a staff removal is hidden from community admins too
    # Admins can't moderate outside their community.
    other = ask(client, writer, title="A question outside the kelp community")
    r = client.post(f"{C}/kelp-lab/moderate", json={"kind": "question", "target_id": other["id"]}, headers=auth(owner))
    assert r.status_code == 404


def test_ban_hides_anonymous_identity_and_blocks_writing(client, db, make_user):
    owner, _ = live(client, make_user)
    writer, asker = make_user("Secret Writer"), make_user()
    q = ask(client, asker, title="Best light level for kelp juveniles?", community="kelp-lab")
    p = answer(client, writer, q["id"], anonymous=True)["post_id"]
    r = client.post(f"{C}/kelp-lab/bans", json={"kind": "post", "target_id": p, "reason": "trolling"},
                    headers=auth(owner))
    assert r.status_code == 201 and "user_id" not in r.json()
    bans = client.get(f"{C}/kelp-lab/bans", headers=auth(owner)).json()["items"]
    assert [b["display_name"] for b in bans] == ["Anonymous member"] and "Secret Writer" not in str(bans)
    assert any("kelp-lab" in n.title for n in notes(db, writer))
    # Banned: can still read, can't ask, answer or vote there.
    assert get(client, writer, q["id"])["id"] == q["id"]
    ask(client, writer, title="Trying to post again after the ban", community="kelp-lab", expect=403)
    answer(client, writer, q["id"], expect=403)
    assert client.put(f"{BASE}/{q['id']}/vote", json={"value": 1}, headers=auth(writer)).status_code == 403
    assert client.get(f"{C}/kelp-lab", headers=auth(writer)).json()["banned"] is True
    # Admins can't ban themselves or each other; unban restores posting.
    own = ask(client, owner, title="Owner question inside the kelp lab", community="kelp-lab")
    assert client.post(f"{C}/kelp-lab/bans", json={"kind": "question", "target_id": own["id"]},
                       headers=auth(owner)).status_code == 403
    r = client.delete(f"{C}/kelp-lab/bans/{bans[0]['ban_id']}", headers=auth(owner))
    assert r.status_code == 204
    answer(client, writer, q["id"])


def test_suspended_community_disappears(client, db, make_user):
    owner, mod = live(client, make_user)
    reader = make_user()
    q = ask(client, owner, title="Kelp question that will be suspended", community="kelp-lab")
    r = client.post(f"{BASE}/staff/communities/kelp-lab/suspend", json={"on": True, "note": "Legal floor review"},
                    headers=auth(mod, "moderator"))
    assert r.json()["status"] == "suspended"
    assert listing(client, reader) == [] and listing(client, owner) == []
    get(client, reader, q["id"], expect=404)
    assert get(client, owner, q["id"])["id"] == q["id"]  # the author still has it
    assert client.get(f"{C}/kelp-lab", headers=auth(reader)).status_code == 404
    client.post(f"{BASE}/staff/communities/kelp-lab/suspend", json={"on": False, "note": "Review finished"},
                headers=auth(mod, "moderator"))
    assert [x["id"] for x in listing(client, reader)] == [q["id"]]


def test_owner_hand_off_and_teen_admin_rule(client, db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_MIN_AGE", "13")  # a younger member (13-17) is a member only while the minimum is 13
    owner, _ = live(client, make_user)
    kid, adult = teen(make_user), make_user()
    join(client, kid)
    join(client, adult)
    # An adult owner may not make a younger member they may not reach an admin (contact rule).
    assert client.post(f"{C}/kelp-lab/admins", json={"user_id": kid.id}, headers=auth(owner)).status_code == 404
    assert client.delete(f"{C}/kelp-lab/admins/{owner.id}", headers=auth(owner)).status_code == 400
    client.post(f"{C}/kelp-lab/admins", json={"user_id": adult.id}, headers=auth(owner))
    assert client.delete(f"{C}/kelp-lab/admins/{owner.id}", headers=auth(adult)).status_code == 403
    r = client.delete(f"{C}/kelp-lab/admins/{owner.id}", headers=auth(owner))
    assert r.status_code == 200 and r.json()["role"] is None
    assert client.get(f"{C}/kelp-lab", headers=auth(adult)).json()["role"] == "owner"


def test_radiants_events(client, db, make_user):
    owner, _ = live(client, make_user)
    voter, writer = make_user(), make_user()
    q = ask(client, writer, title="Kelp question for the karma events", community="kelp-lab")
    anon = answer(client, writer, q["id"], anonymous=True)["post_id"]
    client.put(f"{BASE}/{q['id']}/vote", json={"value": 1}, headers=auth(voter))
    client.put(f"{BASE}/{q['id']}/vote", json={"value": 1}, headers=auth(voter))  # same vote again: no event
    client.put(f"{BASE}/posts/{anon}/vote", json={"value": -1}, headers=auth(voter))
    client.post(f"{C}/kelp-lab/moderate", json={"kind": "post", "target_id": anon}, headers=auth(owner))
    db.expire_all()
    rows = list(db.scalars(select(EventLog).where(EventLog.type.like("questions.%")).order_by(EventLog.created_at)))
    votes = [r.payload for r in rows if r.type == "questions.vote_changed"]
    assert len(votes) == 2
    assert votes[0] == {"target_kind": "question", "target_id": q["id"], "question_id": q["id"],
                        "author_id": writer.id, "value": 1, "previous": 0, "anonymous": False, "group_id": None,
                        "community": "kelp-lab"}
    assert votes[1]["author_id"] is None and votes[1]["anonymous"] is True  # never links an anonymous writer
    assert voter.id not in str(votes)  # stored events never say who voted
    status = [r.payload for r in rows if r.type == "questions.status_changed"]
    assert status == [{"target_kind": "post", "target_id": anon, "status": "removed", "removed_by": "community"}]


def test_teen_communities_not_counted_for_adults(client, db, make_user, monkeypatch):
    monkeypatch.setenv("AGORA_MIN_AGE", "13")  # a younger member (13-17) is a member only while the minimum is 13
    live(client, make_user)
    kid, adult = teen(make_user), make_user()
    ask(client, kid, title="Secret teen question about kelp homework", community="kelp-lab")
    c = client.get(C, headers=auth(adult)).json()
    assert c["popular"][0]["questions"] == 0


def test_communities_of_export_and_erasure(client, db, make_user):
    from agora.modules.questions import api

    owner, _ = live(client, make_user)
    member = make_user()
    join(client, member)
    client.post(f"{C}/kelp-lab/admins", json={"user_id": member.id}, headers=auth(owner))
    assert api.communities_of(db, member.id) == [{"slug": "kelp-lab", "name": "Kelp lab", "fields": []}]
    out = api.export_user_data(db, owner.id)
    assert out["community_roles"] == [{"slug": "kelp-lab", "role": "owner"}]
    assert out["communities_requested"][0]["slug"] == "kelp-lab" and out["communities_joined"] == ["kelp-lab"]
    api.delete_user_data(db, owner.id)
    db.commit()
    got = client.get(f"{C}/kelp-lab", headers=auth(member)).json()
    assert (got["role"], got["members"]) == ("owner", 1)  # ownership passed on, count updated
    assert api.communities_of(db, owner.id) == []
