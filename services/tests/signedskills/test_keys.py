"""Signing keys: proof of possession, history, replacing, retiring, reporting stolen; what exactly is signed."""
from __future__ import annotations

import base64

from agora.core import events
from agora.modules.signedskills import crypto, service
from agora.modules.signedskills.models import SSSignature, SSVersion
from tests.conftest import auth
from tests.signedskills.helpers import PKG, URL, Signer, draft, install, publish, register


def _notes(db, monkeypatch):
    got = []
    real = events.publish
    monkeypatch.setattr(events, "publish", lambda d, t, p, *a, **k: (got.append(p) if t == "notify" else None, real(d, t, p, *a, **k))[1])
    return got


def test_a_key_needs_proof_that_it_is_yours(world):
    author, endorser, _, client = world
    s = Signer()
    for body in ({"public_key": s.pub, "proof": Signer().raw(b"x")}, s.key_body(endorser.id)):  # made by another key / for another member
        assert client.put(f"{URL}/keys/me", json=body, headers=auth(author)).status_code == 400
    register(client, author, s)
    assert client.put(f"{URL}/keys/me", json=s.key_body(endorser.id), headers=auth(endorser)).status_code == 409  # one key, one member


def test_unusable_keys_are_refused():
    p = 2**255 - 19
    for y in (0, 1, p - 1, p, p + 1):
        assert not crypto.valid_public_key(base64.b64encode(y.to_bytes(32, "little")).decode())
    assert not crypto.valid_public_key(base64.b64encode(b"a" * 31).decode())
    assert crypto.valid_public_key(Signer().pub)


def test_replacing_a_key_needs_a_fresh_sign_in_and_keeps_old_signatures(world, db, monkeypatch):
    author, _, _, client = world
    notes = _notes(db, monkeypatch)
    old, v = publish(client, author)
    new = Signer()
    stale = {"Authorization": auth(author)["Authorization"] + "&at=1"}
    from agora.core.auth import Principal, get_principal
    client.app.dependency_overrides[get_principal] = lambda: Principal(user_id=author.id, roles=set(), is_agent=False, auth_time=None)
    try:
        r = client.put(f"{URL}/keys/me", json=new.key_body(author.id), headers=stale)
    finally:
        client.app.dependency_overrides.pop(get_principal)
    assert r.status_code == 401 and r.json()["detail"]["code"] == "reauth_required"
    register(client, author, new)
    assert any(n["kind"] == "security.skill_key_changed" for n in notes)
    me = client.get(f"{URL}/keys/me", headers=auth(author)).json()
    assert me["public_key"] == new.pub and [k["retired_reason"] for k in me["history"]] == ["", "replaced"]
    got = client.get(f"{URL}/versions/{v['version_id']}", headers=auth(author)).json()
    assert got["verification"]["ok"] and got["signers"][0]["key_id"] == crypto.key_id(old.pub)
    # the old key signs nothing new and cannot come back
    v2 = draft(client, author, {**PKG, "instructions": "Always cite two sources."}, v["skill_id"])
    assert client.post(f"{URL}/versions/{v2['version_id']}/sign", json={"signature": old.sign(v2)}, headers=auth(author)).status_code == 400
    assert client.put(f"{URL}/keys/me", json=old.key_body(author.id), headers=auth(author)).status_code == 409


def test_a_stolen_key_withdraws_what_it_signed(world, db, monkeypatch):
    author, endorser, rando, client = world
    s, v = publish(client, author)
    e = register(client, endorser)
    client.post(f"{URL}/versions/{v['version_id']}/endorse", json={"signature": e.sign(v, "endorse", endorser.id)}, headers=auth(endorser))
    assert install(client, rando, v["version_id"], "agent", rando.id).status_code == 201
    notes = _notes(db, monkeypatch)
    # an endorser's stolen key removes the endorsement, not the skill
    assert client.post(f"{URL}/keys/me/retire", json={"compromised": True}, headers=auth(endorser)).json()["withdrawn"] == 0
    got = client.get(f"{URL}/versions/{v['version_id']}", headers=auth(rando)).json()
    assert got["endorsements"] == 0 and got["verification"]["ok"]
    # the author replaced the key first and finds out later that the old one was stolen
    register(client, author)
    r = client.post(f"{URL}/keys/me/retire", json={"compromised": True, "key_id": crypto.key_id(s.pub)}, headers=auth(author)).json()
    assert r["withdrawn"] == 1
    listed = client.get(f"{URL}/installs?target_kind=agent&target_id={rando.id}", headers=auth(rando)).json()
    assert listed[0]["status"] == "withdrawn"
    told = [n for n in notes if n["kind"] == "signedskills.withdrawn"]
    assert [n["user_id"] for n in told] == [rando.id] and "stolen" in told[0]["body"]
    assert client.get(f"{URL}/keys/me", headers=auth(author)).json()["public_key"]  # the new key stays


def test_a_retired_key_leaves_its_skills_alone(world):
    author, _, _, client = world
    _, v = publish(client, author)
    assert client.post(f"{URL}/keys/me/retire", json={}, headers=auth(author)).json()["withdrawn"] == 0
    assert client.get(f"{URL}/versions/{v['version_id']}", headers=auth(author)).json()["verification"]["ok"]
    assert client.get(f"{URL}/keys/me", headers=auth(author)).json()["public_key"] is None
    v2 = draft(client, author, PKG, v["skill_id"])
    r = client.post(f"{URL}/versions/{v2['version_id']}/sign", json={"signature": "AA=="}, headers=auth(author))
    assert r.status_code == 400 and "key" in r.json()["detail"]


def test_a_signature_counts_for_one_role_version_name_and_person(world, db):
    author, endorser, _, client = world
    s, v = publish(client, author)
    e = register(client, endorser)
    url = f"{URL}/versions/{v['version_id']}/endorse"
    for bad in ({**v, "name": "Other"}, {**v, "version": 2}, {**v, "skill_id": "x"}, {**v, "author": {"id": endorser.id}}):
        assert client.post(url, json={"signature": e.sign(bad, "endorse", endorser.id)}, headers=auth(endorser)).status_code == 400
    assert client.post(url, json={"signature": e.sign(v, "author", endorser.id)}, headers=auth(endorser)).status_code == 400
    assert client.post(url, json={"signature": e.sign(v, "endorse", endorser.id)}, headers=auth(endorser)).status_code == 200
    assert client.post(url, json={"signature": e.sign(v, "endorse", endorser.id)}, headers=auth(endorser)).status_code == 409
    # Agora's own signature names what it vouches for; changing that breaks it
    row = db.query(SSSignature).filter_by(version_id=v["version_id"], kind="agora").one()
    assert row.statement["tests_passed"] == row.statement["tests_total"] == 1 and row.statement["author_key"] == s.pub
    row.statement = {**row.statement, "tests_total": 9, "tests_passed": 9}
    db.flush()
    assert not service.verify_version(db, db.get(SSVersion, v["version_id"]))["ok"]
    assert client.delete(url, headers=auth(endorser)).status_code == 204
    assert client.delete(url, headers=auth(endorser)).status_code == 404
