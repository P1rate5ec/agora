"""Split keys: Agora stores only pieces it cannot open; k agents and the recipient do the rest on their devices."""
import json

import pytest
from fastapi import HTTPException

from agora.core.ids import utcnow
from agora.modules.ifwevanish import release, service, views
from agora.modules.ifwevanish.material import Protection
from agora.modules.vault import protocol
from tests.conftest import auth
from tests.ifwevanish.helpers import (
    KEY,
    KEY_B64,
    SHA2,
    WHERE,
    connect,
    give_key,
    notices,
    random_key,
    rebuild,
    rewrap,
    run_worker,
    split,
    world,
)
from tests.ifwevanish.test_ifwevanish import refused, to_releasable


def hand_over(db, w, agent, *recipients):
    mine = release.my_share(db, w.d.id, agent.id)
    release.approve_release(db, w.d.id, agent.id,
                            [rewrap(db, mine["envelope"], w.priv[agent.id], r) for r in recipients or (w.cust,)])


def test_split_key_release_end_to_end(db, make_user):
    w = world(db, make_user, "threshold")
    assert w.d.key_seal_id is None and w.d.mode == "threshold"
    to_releasable(db, w)
    hand_over(db, w, w.a1)
    assert w.d.state == "releasable"
    hand_over(db, w, w.a3)
    assert w.d.state == "released"
    late = release.my_share(db, w.d.id, w.a2.id)["recipients"][0]
    assert late["enough"] and not late["handed_over"]  # the third agent has nothing left to do
    seen = views.to_dict(db, w.d, w.a2.id)
    assert seen["your_agent"] == {"accepted": False, "approved": False} and "your_agent" not in views.to_dict(db, w.d, w.admin.id)
    assert views.list_for(db, w.cust.id)["items"][0]["needs_you"]
    got = release.key_for(db, w.d.id, w.cust.id)
    assert not views.list_for(db, w.cust.id)["items"][0]["needs_you"]  # opened: not asked for ever
    assert "key_b64" not in got and rebuild(got["shares"], w.priv[w.cust.id]) == KEY


def test_agora_never_stores_the_key(db, make_user):
    """Everything the module and the seal store about the deposit, before and after release, without the key in it."""
    from sqlalchemy import select

    from agora.modules.ifwevanish.models import IwvAgent, IwvDeposit, IwvHandover
    from agora.modules.seal.models import Seal

    w = world(db, make_user, "threshold")
    to_releasable(db, w)
    hand_over(db, w, w.a1)
    hand_over(db, w, w.a2)
    rows = [r for m in (IwvAgent, IwvDeposit, IwvHandover, Seal) for r in db.execute(select(m)).scalars()]
    dump = json.dumps([{c.name: str(getattr(r, c.name)) for c in r.__table__.columns} for r in rows])
    assert KEY_B64 not in dump and "KKKK" not in dump
    assert all(s.ciphertext is None for s in db.execute(select(Seal)).scalars())


def test_agents_get_their_piece_only_when_a_release_is_due(db, client, make_user):
    w = world(db, make_user, "threshold")
    url = f"/v1/ifwevanish/deposits/{w.d.id}/my-share"
    assert client.get(url, headers=auth(w.a1)).status_code == 409
    assert "envelope" not in json.dumps(client.get(url[:-9], headers=auth(w.a1)).json())
    to_releasable(db, w)
    db.commit()
    assert client.get(url, headers=auth(w.a1)).json()["envelope"]["ct"]
    assert client.get(url, headers=auth(w.cust)).status_code == 403
    assert client.get(url, headers=auth(w.other)).status_code == 404
    body = client.get(url[:-9], headers=auth(w.cust)).json()
    assert "decide" not in body["can"]


def test_pieces_must_fit_the_agents_and_their_current_keys(db, make_user):
    w = world(db, make_user, "threshold")
    ids = [a.id for a in w.agents]

    def version(prot, agents=ids, k=2):
        return service.new_version(db, w.d.id, w.admin.id, SHA2, prot, agents, k, WHERE)

    refused(400, version, split(db, w.agents[:2], 2))  # one agent without a piece
    refused(400, version, Protection())
    both = split(db, w.agents, 2)
    both.key_b64 = KEY_B64
    refused(400, version, both)  # split and handed to Agora at once would defeat the split
    bad = split(db, w.agents, 2)
    bad.shares[0].envelope = {"v": 1, "alg": "x", "epk": "AA==", "nonce": "AA==", "ct": "AA=="}
    refused(400, version, bad)
    stale = split(db, w.agents, 2)
    give_key(db, w.a2)
    refused(409, version, stale)
    db.rollback()
    nokey = make_user()
    connect(db, w.admin, nokey)
    prot = split(db, w.agents, 2)
    prot.shares[2].agent_id = nokey.id
    refused(409, version, prot, [w.a1.id, w.a2.id, nokey.id])


def test_split_again_for_new_agents_without_the_material(db, make_user):
    w = world(db, make_user, "threshold")
    new = make_user()
    connect(db, w.admin, new)
    w.priv[new.id] = give_key(db, new)
    refused(404, release.owner_key, db, w.d.id, w.admin2.id)  # wrapped to the person who uploaded it
    mine = release.owner_key(db, w.d.id, w.admin.id)
    key = protocol.unwrap_key(mine["envelope"], w.priv[w.admin.id])
    assert key == KEY
    team = [w.a1, w.a2, new]
    refused(400, service.set_agents, db, w.d.id, w.admin.id, [a.id for a in team], 2)
    service.set_agents(db, w.d.id, w.admin.id, [a.id for a in team], 2, split(db, team, 2, key, owner=w.admin))
    to_releasable(db, w)
    hand_over(db, w, w.a1)
    hand_over(db, w, new)
    assert rebuild(release.key_for(db, w.d.id, w.cust.id)["shares"], w.priv[w.cust.id]) == KEY


def test_approvals_for_different_recipients_do_not_add_up(db, make_user):
    w = world(db, make_user, "threshold")
    second = make_user()
    connect(db, w.admin, second)
    service.add_beneficiary(db, w.d.id, w.admin.id, second.id)
    to_releasable(db, w)
    w.priv[second.id] = give_key(db, second)  # made only when needed: fine
    hand_over(db, w, w.a1, w.cust)
    hand_over(db, w, w.a2, second)
    assert w.d.state == "releasable"  # nobody could open it yet
    hand_over(db, w, w.a3, w.cust)
    assert w.d.state == "released"
    waiting = release.key_for(db, w.d.id, second.id)
    assert waiting["shares_ready"] == 1 and waiting["shares"] == []
    hand_over(db, w, w.a3, second)  # agents can still help after the release
    assert rebuild(release.key_for(db, w.d.id, second.id)["shares"], w.priv[second.id]) == KEY
    assert "A sealed deposit is ready for you" in notices(db, second)


def test_a_recipient_with_a_new_key_asks_the_agents_again(db, make_user):
    w = world(db, make_user, "threshold")
    to_releasable(db, w)
    hand_over(db, w, w.a1)
    stale = release.my_share(db, w.d.id, w.a2.id)
    piece = rewrap(db, stale["envelope"], w.priv[w.a2.id], w.cust)
    w.priv[w.cust.id] = give_key(db, w.cust)
    refused(409, release.approve_release, db, w.d.id, w.a2.id, [piece])
    assert release.my_share(db, w.d.id, w.a1.id)["recipients"][0]["handed_over"] is False
    hand_over(db, w, w.a2)
    assert w.d.state == "releasable"  # the piece wrapped to the old key does not count
    hand_over(db, w, w.a1)
    assert rebuild(release.key_for(db, w.d.id, w.cust.id)["shares"], w.priv[w.cust.id]) == KEY


def test_handing_over_needs_a_piece_and_a_real_recipient(db, make_user):
    w = world(db, make_user, "threshold")
    to_releasable(db, w)
    refused(400, release.approve_release, db, w.d.id, w.a1.id)
    give_key(db, w.other)
    mine = release.my_share(db, w.d.id, w.a1.id)
    refused(400, release.approve_release, db, w.d.id, w.a1.id, [rewrap(db, mine["envelope"], w.priv[w.a1.id], w.other)])


def test_still_here_takes_back_pieces_already_handed_over(db, make_user):
    from sqlalchemy import select

    from agora.modules.ifwevanish.models import IwvHandover

    w = world(db, make_user, "threshold")
    to_releasable(db, w)
    hand_over(db, w, w.a1)
    service.heartbeat(db, w.d.id, w.member.id)
    assert db.execute(select(IwvHandover)).first() is None
    refused(409, release.my_share, db, w.d.id, w.a1.id)


def test_two_agents_left_the_release_still_works_with_the_others(db, make_user):
    w = world(db, make_user, "threshold")
    service.leave(db, w.d.id, w.a2.id, "agent")
    db.commit()
    to_releasable(db, w)
    hand_over(db, w, w.a1)
    hand_over(db, w, w.a3)
    assert w.d.state == "released"


def test_cancel_wipes_the_pieces(db, make_user):
    w = world(db, make_user, "threshold")
    service.request_cancel(db, w.d.id, w.admin.id)
    run_worker(db, utcnow(), 7.5)
    assert w.d.state == "cancelled" and w.d.owner_envelope is None
    assert all(a.envelope is None for a in service.people.agents_of(db, w.d.id))


def test_split_needs_the_vault(db, make_user, monkeypatch):
    from agora.core.release_gate import FeatureUnavailable
    from agora.modules.ifwevanish import material

    w = world(db, make_user, "threshold")
    prot = split(db, w.agents, 2, random_key())

    class Off:
        def key_fingerprint(self, *_a):
            raise FeatureUnavailable("vault")

    monkeypatch.setattr(material, "vault", lambda: Off())
    monkeypatch.setattr(service.people, "vault", lambda: Off())
    with pytest.raises(HTTPException) as e:
        service.new_version(db, w.d.id, w.admin.id, SHA2, prot, [a.id for a in w.agents], 2, WHERE)
    assert e.value.status_code == 403
    assert service.people.health(db, w.d)["agents_ready"] == 3  # not known to be broken: no false alarm


def test_routes_full_round(client, db, make_user):
    w = world(db, make_user, "threshold")
    prot = split(db, w.agents, 2, owner=w.admin)
    shares = [{"user_id": s.agent_id, "envelope": s.envelope, "fingerprint": s.fingerprint} for s in prot.shares]
    import base64

    from tests.ifwevanish.helpers import COPY, SHA

    r = client.post("/v1/ifwevanish/deposits", headers=auth(w.admin), json={
        "title": "Small one", "artifact_sha256": SHA, "ciphertext_b64": base64.b64encode(COPY).decode(),
        "release_agents": [a.id for a in w.agents], "k": 2, "shares": shares, "share_ref": prot.share_ref,
        "owner_envelope": prot.owner_envelope, "group_id": w.group.id, "beneficiaries": [{"user_id": w.cust.id}],
        "client_ref": "form-12345"})
    assert r.status_code == 200, r.text
    body = r.json()
    url = f"/v1/ifwevanish/deposits/{body['id']}"
    assert body["mode"] == "threshold" and body["has_copy"] and body["agents"][0]["public_key"]
    assert client.post(f"{url}/accept", headers=auth(w.a1)).status_code == 200
    assert client.get(f"{url}/versions", headers=auth(w.cust)).json()[0]["version"] == 1
    assert client.get(f"{url}/owner-key", headers=auth(w.admin)).status_code == 200
    db.expire_all()
    w.d = db.get(type(w.d), body["id"])
    to_releasable(db, w)
    db.commit()
    for a in (w.a1, w.a2):
        env = client.get(f"{url}/my-share", headers=auth(a)).json()["envelope"]
        s = rewrap(db, env, w.priv[a.id], w.cust)
        r = client.post(f"{url}/approve-release", headers=auth(a), json={
            "shares": [{"user_id": s.agent_id, "envelope": s.envelope, "fingerprint": s.fingerprint}]})
        assert r.status_code == 200, r.text
    assert r.json()["state"] == "released"
    assert client.get(f"{url}/copy", headers=auth(w.admin)).status_code == 404
    got = client.get(f"{url}/copy", headers=auth(w.cust)).json()
    assert base64.b64decode(got["ciphertext_b64"]) == COPY


def test_the_form_learns_who_can_be_named_and_nothing_more(client, db, make_user):
    w = world(db, make_user, "threshold")
    young = make_user(adult_confirmed=False)
    connect(db, w.admin, young)
    nokey = make_user()
    connect(db, w.admin, nokey)
    give_key(db, w.other)
    ids = f"{w.a1.id},{nokey.id},{young.id},{w.other.id},nobody"
    r = client.get("/v1/ifwevanish/people/keys", params={"user_ids": ids}, headers=auth(w.admin)).json()
    assert r[0]["can_name"] and r[0]["public_key"] and r[1]["can_name"] and r[1]["public_key"] is None
    assert [{**x, "user_id": ""} for x in r[2:]] == [
        {"user_id": "", "can_name": False, "fingerprint": None, "public_key": None}] * 3
    connect(db, w.admin, w.member)
    url = "/v1/ifwevanish/people"
    everyone = {x["user_id"] for x in client.get(url, headers=auth(w.admin)).json()["items"]}
    assert w.member.id in everyone and young.id not in everyone and w.other.id not in everyone
    outside = client.get(url, params={"group_id": w.group.id}, headers=auth(w.admin)).json()["items"]
    assert {x["user_id"] for x in outside} == everyone - {w.member.id}
    assert client.get(url, params={"group_id": w.group.id}, headers=auth(w.other)).status_code == 404
