"""The promises to members: no search, no oracles, pen names only, opt-out at once."""
from sqlalchemy import select

from agora.core.events import publish
from agora.modules.business.models import BusinessIntro
from tests.business.helpers import MESSAGE, intro, join_by_link, make_org, opt_in, post_brief, set_plan
from tests.conftest import auth


def _paid(client, make_user, name="Fold Labs", slug="fold-labs", plan="startup_plus"):
    owner, admin = make_user("Owner"), make_user("Admin")
    make_org(client, owner, name=name)
    set_plan(client, admin, slug, plan)
    return owner, admin


def test_every_refusal_reads_the_same_and_keeps_no_member_id(client, db, make_user):
    owner, _ = _paid(client, make_user)
    never, paused, wrong, muted, blocker, young = (make_user(n) for n in ("a", "b", "c", "d", "e", "f"))
    for u in (paused, muted, blocker):
        opt_in(client, u)
    opt_in(client, wrong, ["hiring"])
    client.post("/v1/business/me/stop-all", headers=auth(paused))
    client.post("/v1/business/me/muted", json={"slug": "fold-labs"}, headers=auth(muted))
    assert client.post(f"/v1/moderation/blocks/{owner.id}", headers=auth(blocker)).status_code < 300
    young.adult_confirmed = False
    db.commit()
    answers = [intro(client, owner, user_id=u) for u in
               [never.id, paused.id, wrong.id, muted.id, blocker.id, young.id, "nobody", owner.id]]
    assert {(r.status_code, r.text) for r in answers} == {(403, answers[0].text)}
    rows = db.execute(select(BusinessIntro)).scalars().all()
    assert len(rows) == 8 and all(r.status == "refused" and r.user_id == "" and r.message == "" for r in rows)
    usage = client.get("/v1/business/orgs/fold-labs/usage", headers=auth(owner)).json()
    assert usage["intros_used"] == 0
    assert client.get("/v1/business/orgs/fold-labs/intros", headers=auth(owner)).json() == []


def test_a_bad_message_cannot_probe_opt_in(client, make_user, monkeypatch):
    owner, _ = _paid(client, make_user)
    yes, no = make_user("yes"), make_user("no")
    opt_in(client, yes)
    monkeypatch.setattr("agora.modules.moderation.api.check_text", lambda t: (False, ["spam"]))
    a, b = intro(client, owner, user_id=yes.id), intro(client, owner, user_id=no.id)
    assert (a.status_code, a.json()) == (b.status_code, b.json()) and a.status_code == 400


def test_refused_attempts_are_limited(client, make_user):
    owner, _ = _paid(client, make_user)
    codes = [intro(client, owner, user_id=f"nobody{i}").status_code for i in range(26)]
    assert codes[:25] == [403] * 25 and codes[25] == 409


def test_pen_name_cannot_be_matched_to_a_profile(client, make_user, chat):
    """Follow up with a raised hand, then try real ids: each looks exactly like a normal send."""
    owner, _ = _paid(client, make_user)
    member, other = make_user("Member Realname"), make_user("Other")
    opt_in(client, member)
    opt_in(client, other)
    bid = post_brief(client, owner)
    client.post(f"/v1/business/briefs/{bid}/hands", json={}, headers=auth(member))
    hand = client.get("/v1/business/orgs/fold-labs/hands", headers=auth(owner)).json()[0]
    first = intro(client, owner, hand_id=hand["id"])
    probes = [intro(client, owner, user_id=member.id), intro(client, owner, user_id=other.id)]
    assert [(r.status_code, r.json()["status"]) for r in [first, *probes]] == [(201, "pending")] * 3
    sent = client.get("/v1/business/orgs/fold-labs/intros", headers=auth(owner))
    assert member.id not in sent.text and "Realname" not in sent.text
    assert [x["status"] for x in sent.json()] == ["sent"] * 3
    assert sorted(str(x["to"]) for x in sent.json()) == ["Agora member", "None", "None"]
    got = client.get("/v1/business/me", headers=auth(member)).json()["intros"]
    assert len(got) == 1  # the repeat to the same person was never delivered
    client.post(f"/v1/business/intros/{got[0]['id']}/answer", json={"accept": False}, headers=auth(member))
    after = client.get("/v1/business/orgs/fold-labs/intros", headers=auth(owner)).json()
    assert [x["status"] for x in after] == ["sent"] * 3  # "declined" is never shown
    assert intro(client, owner, user_id=member.id).status_code == 201  # held quietly after a decline
    assert len(client.get("/v1/business/me", headers=auth(member)).json()["intros"]) == 1


def test_stop_all_and_mute_take_effect_at_once(client, make_user):
    owner, _ = _paid(client, make_user)
    member = make_user("m")
    opt_in(client, member)
    assert intro(client, owner, user_id=member.id).status_code == 201
    iid = client.get("/v1/business/me", headers=auth(member)).json()["intros"][0]["id"]
    bot = make_user("bot", is_agent=True, owner_user_id=member.id)
    assert client.put("/v1/business/me/optin", json={"categories": ["hiring"]}, headers=auth(bot)).status_code == 403
    client.post("/v1/business/me/stop-all", headers=auth(member))
    assert intro(client, owner, user_id=member.id).status_code == 403
    me = client.get("/v1/business/me", headers=auth(member)).json()
    assert me["intros"][0]["status"] == "declined"
    r = client.post(f"/v1/business/intros/{iid}/answer", json={"accept": True}, headers=auth(member))
    assert r.status_code == 409


def test_chat_and_pen_name_stay_apart(client, make_user, chat, monkeypatch):
    monkeypatch.setattr("agora.modules.profile.api.persona_for",
                        lambda db, uid: {"pen_name": "quiet-heron", "badges": []})
    owner, _ = _paid(client, make_user)
    teammate, member = make_user("Team"), make_user("m")
    join_by_link(client, owner, teammate)
    bid = post_brief(client, owner)
    client.post(f"/v1/business/briefs/{bid}/hands", json={}, headers=auth(member))
    hand = client.get("/v1/business/orgs/fold-labs/hands", headers=auth(owner)).json()[0]
    r = client.post(f"/v1/business/hands/{hand['id']}/answer", json={"accept": True}, headers=auth(owner))
    assert r.json()["conversation_id"]
    mine = client.get("/v1/business/orgs/fold-labs/hands", headers=auth(owner)).json()[0]
    theirs = client.get("/v1/business/orgs/fold-labs/hands", headers=auth(teammate)).json()[0]
    assert mine["conversation_id"] and theirs["conversation_id"] is None
    opt_in(client, member)
    intro(client, owner, user_id=member.id)
    iid = client.get("/v1/business/me", headers=auth(member)).json()["intros"][0]["id"]
    client.post(f"/v1/business/intros/{iid}/answer", json={"accept": True}, headers=auth(member))
    assert "quiet-heron" not in str(chat.calls)


def test_joining_the_team_withdraws_your_own_hand(client, make_user):
    owner, _ = _paid(client, make_user)
    member = make_user("m")
    bid = post_brief(client, owner)
    client.post(f"/v1/business/briefs/{bid}/hands", json={"note": "hi"}, headers=auth(member))
    join_by_link(client, owner, member)
    assert client.get("/v1/business/orgs/fold-labs/hands", headers=auth(owner)).json() == []


def test_removed_teammate_loses_access_and_their_requests_close(client, make_user):
    owner, _ = _paid(client, make_user)
    teammate, member = make_user("Team"), make_user("m")
    seat_id = join_by_link(client, owner, teammate, role="admin")
    opt_in(client, member)
    assert intro(client, teammate, user_id=member.id).status_code == 201
    assert client.delete(f"/v1/business/orgs/fold-labs/seats/{seat_id}", headers=auth(owner)).status_code == 204
    for path in ("hands", "usage", "intros", "seats", "briefs"):
        assert client.get(f"/v1/business/orgs/fold-labs/{path}", headers=auth(teammate)).status_code == 403
    got = client.get("/v1/business/me", headers=auth(member)).json()["intros"][0]
    assert got["open"] is False
    r = client.post(f"/v1/business/intros/{got['id']}/answer", json={"accept": True}, headers=auth(member))
    assert r.status_code == 409


def test_account_deletion_does_not_change_what_the_org_can_tell(client, db, make_user):
    owner, _ = _paid(client, make_user)
    member = make_user("m")
    opt_in(client, member)
    bid = post_brief(client, owner)
    client.post(f"/v1/business/briefs/{bid}/hands", json={}, headers=auth(member))
    hand = client.get("/v1/business/orgs/fold-labs/hands", headers=auth(owner)).json()[0]
    intro(client, owner, hand_id=hand["id"])
    intro(client, owner, user_id=member.id)
    publish(db, "user.deleted", {"user_id": member.id})
    db.commit()
    sent = client.get("/v1/business/orgs/fold-labs/intros", headers=auth(owner)).json()
    assert [(x["status"], x["to"], x["message"]) for x in sent] == [("sent", None, MESSAGE)] * 2
    assert client.get("/v1/business/orgs/fold-labs/usage", headers=auth(owner)).json()["intros_used"] == 2
    assert not db.execute(select(BusinessIntro).where(BusinessIntro.user_id == member.id)).first()


def test_outsiders_learn_nothing_about_ids(client, make_user):
    owner, outsider, member = make_user("o"), make_user("x"), make_user("m")
    make_org(client, owner)
    bid = post_brief(client, owner)
    hid = client.post(f"/v1/business/briefs/{bid}/hands", json={}, headers=auth(member)).json()["id"]
    h = auth(outsider)
    assert client.post(f"/v1/business/briefs/{bid}/close", headers=h).status_code == 404
    assert client.delete(f"/v1/business/briefs/{bid}", headers=h).status_code == 404
    assert client.post(f"/v1/business/hands/{hid}/answer", json={"accept": True}, headers=h).status_code == 404
    assert client.delete(f"/v1/business/hands/{hid}", headers=h).status_code == 404
