"""Access to linked things, sealed text that never changes, confirm/dispute/remove, amendments, verification,
modules switched off, deletion."""
import hashlib
import json
from datetime import timedelta

import pytest

from agora.core import events
from agora.core.groups import create_group
from agora.core.ids import utcnow
from agora.core.models import User
from agora.modules.humanhand import api, verify
from agora.modules.ipregistry import api as ip
from agora.modules.requests.models import Connection
from agora.modules.seal import api as seal_api
from tests.conftest import auth

SHA = hashlib.sha256(b"notebook page").hexdigest()
P = "/v1/humanhand"


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.setenv("AGORA_FLAG_HUMANHAND", "1")


def _connect(db, a, b):
    x, y = sorted([a.id, b.id])
    db.add(Connection(user_a=x, user_b=y))
    db.commit()


@pytest.fixture
def world(client, db, make_user):
    a, b, s = make_user("Ada"), make_user("Ben"), make_user("Sam")
    g = create_group(db, "Lab", a.id, [b.id])
    db.commit()
    return a, b, s, g


def _record(client, who, **body):
    r = client.post(f"{P}/records", json={"title": "Paper", **body}, headers=auth(who))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _entry(client, who, rid, **body):
    data = {"category": "conception", "happened_at": "2026-11-01", "summary": "Posed the question", **body}
    return client.post(f"{P}/records/{rid}/entries", json=data, headers=auth(who))


def _sealed(client, world, **entry):
    a, b, _s, g = world
    rid = _record(client, a, group_id=g.id)
    assert _entry(client, a, rid, **entry).status_code == 200
    e = _entry(client, a, rid, user_id=b.id, category="key_decision", summary="Chose the method").json()
    assert client.post(f"{P}/entries/{e['id']}/confirm", headers=auth(b)).status_code == 200
    assert client.post(f"{P}/records/{rid}/seal", headers=auth(a)).status_code == 200
    return rid


def _export(client, who, rid):
    r = client.get(f"{P}/records/{rid}/export/record", headers=auth(who))
    assert r.status_code == 200, r.text
    return r.json()


def _verify(client, bundle):
    r = client.post(f"{P}/verify", json={"record": bundle})  # no account needed
    assert r.status_code == 200, r.text
    return r.json()


def test_someone_elses_private_item_and_seal_are_refused_and_never_shown(client, db, world, make_user):
    a, _b, s, g = world
    title = ip.create_title(db, s.id, "dataset", "Secret set", SHA, group_id=None, meta={"visibility": "private"})
    seal = seal_api.seal_hash(db, s.id, SHA, "note")
    db.commit()
    tid = title["title_id"] if "title_id" in title else title["id"]
    r = client.post(f"{P}/records", json={"title": "Mine", "item_id": tid}, headers=auth(a))
    assert r.status_code == 422 and SHA not in r.text
    rid = _record(client, a, group_id=g.id)
    for ev in ({"type": "ipregistry", "ref": tid}, {"type": "seal", "ref": seal["seal_id"]}):
        r = _entry(client, a, rid, evidence=[ev])
        assert r.status_code == 422 and SHA not in r.text, ev
    assert _entry(client, a, rid).status_code == 200
    inv = client.get(f"{P}/records/{rid}/export/inventorship", headers=auth(a)).json()
    assert inv["item_trail"] == [] and inv["proofs"] == {}


def test_my_evidence_is_hidden_from_viewers_who_cannot_open_it(client, db, world):
    a, b, _s, _g = world
    seal = seal_api.seal_hash(db, a.id, SHA, "note")
    db.commit()
    rid = _sealed(client, world, evidence=[{"type": "seal", "ref": seal["seal_id"], "label": "My notebook"}])
    mine, theirs = _export(client, a, rid), _export(client, b, rid)
    assert SHA in json.dumps(mine) and mine["canonical"] == theirs["canonical"]
    assert SHA not in json.dumps(theirs) and seal["seal_id"] not in json.dumps(theirs)
    shown = client.get(f"{P}/records/{rid}", headers=auth(b)).text
    assert SHA not in shown and seal["seal_id"] not in shown and "My notebook" in shown
    out = _verify(client, theirs)
    assert out["verdict"] == "unchanged" and out["withheld"] == 1


def test_sealed_text_survives_rename_and_deletion(client, db, world):
    a, b, _s, _g = world
    rid = _sealed(client, world)
    before = _export(client, a, rid)
    db.get(User, b.id).display_name = "Somebody Else"
    db.commit()
    after = _export(client, a, rid)
    assert after["canonical"] == before["canonical"] and "Ben" in json.dumps(after["openings"])
    assert _verify(client, before)["verdict"] == "unchanged"
    api.delete_user_data(db, b.id)
    db.commit()
    erased = _export(client, a, rid)
    assert erased["canonical"] == before["canonical"]
    assert "Ben" not in json.dumps(erased) and "Chose the method" not in json.dumps(erased)
    assert _verify(client, erased)["verdict"] == "unchanged" and _verify(client, erased)["withheld"] == 1
    view = client.get(f"{P}/records/{rid}", headers=auth(a)).json()
    assert "(deleted account)" in [e["name"] for e in view["human_contributions"]]


def test_verify_spots_every_change(client, world):
    a = world[0]
    good = _export(client, a, _sealed(client, world))
    assert verify.check(good)["ok"]
    body = json.loads(good["canonical"])
    text = good["canonical"].replace("Paper", "Other")
    changed_text = {**good, "canonical": text}
    rehashed = {**changed_text, "content_sha256": hashlib.sha256(text.encode()).hexdigest()}
    names = json.loads(json.dumps(good))
    names["openings"]["contributions"]["1"]["name"] = "Mallory"
    extra = {**good, "inventor": "Mallory"}
    assert body["title"] == "Paper"
    assert _verify(client, changed_text)["verdict"] == "changed"
    assert _verify(client, rehashed)["verdict"] == "not_recognised"
    assert _verify(client, names)["verdict"] == "changed"
    assert _verify(client, extra)["verdict"] == "changed"
    assert _verify(client, {"nonsense": True})["verdict"] == "changed"
    assert _verify(client, {**good, "canonical": "[" * 100_000})["verdict"] == "changed"
    assert _verify(client, {**good, "openings": ["x"], "signature": "y"})["verdict"] == "changed"
    hashed = client.post(f"{P}/verify", json={"content_sha256": good["content_sha256"],
                                              "signature": good["signature"]["signature"]}).json()
    assert hashed["known"] and hashed["signature_ok"] and set(hashed) == {
        "known", "signature_ok", "superseded", "sealed_at", "public_key", "timestamp", "has_timestamp"}
    assert set(hashed["timestamp"]) == {"at", "entry_hash"}  # nothing about the record or its people
    assert not client.post(f"{P}/verify", json={"content_sha256": "0" * 64}).json()["known"]


def test_works_with_seal_and_registry_and_agents_off(client, db, world, monkeypatch):
    from agora.modules.humanhand import access

    monkeypatch.setattr(access, "running", lambda m: m not in ("seal", "ipregistry", "agents", "vault"))
    a = world[0]
    rid = _sealed(client, world, evidence=[{"type": "file", "sha256": SHA, "label": "raw data"}])
    out = _export(client, a, rid)
    assert out["seal"] is None and _verify(client, out)["verdict"] == "unchanged"
    assert client.get(f"{P}/records/{rid}/export/inventorship", headers=auth(a)).status_code == 200
    assert client.get(f"{P}/pickables", headers=auth(a)).json()["seals"] == []
    other = _record(client, a)
    r = _entry(client, a, other, evidence=[{"type": "seal", "ref": "x"}])
    assert r.status_code == 422 and "not available" in r.json()["detail"]
    assert client.post(f"{P}/records/{other}/ai-uses/import", headers=auth(a)).json() == {"imported": []}


def test_dispute_blocks_sealing_until_removed_and_people_are_told(client, db, world):
    a, b, _s, g = world
    told: list[dict] = []
    events.subscribe("notify")(lambda _db, p: told.append(p))
    rid = _record(client, a, group_id=g.id)
    _entry(client, a, rid)
    e = _entry(client, a, rid, user_id=b.id).json()
    assert [n["user_id"] for n in told if n["kind"] == "humanhand.named"] == [b.id]
    assert told[-1]["data"]["link"] == f"/human-hand/{rid}" and "Posed" not in told[-1]["body"]
    r = client.post(f"{P}/entries/{e['id']}/dispute", json={"reason": "I did not do this"}, headers=auth(b))
    assert r.json()["state"] == "disputed" and told[-1]["user_id"] == a.id
    view = client.get(f"{P}/records/{rid}", headers=auth(a)).json()
    assert any("disputes" in x for x in view["blockers"])
    assert client.post(f"{P}/records/{rid}/seal", headers=auth(a)).status_code == 422
    assert client.delete(f"{P}/records/{rid}/entries/{e['id']}", headers=auth(a)).status_code == 200
    assert client.post(f"{P}/records/{rid}/seal", headers=auth(a)).status_code == 200


def test_only_people_you_work_with_can_be_named_and_they_can_leave(client, db, world):
    a, _b, s, _g = world
    rid = _record(client, a)
    assert _entry(client, a, rid, user_id=s.id).status_code == 422
    _connect(db, a, s)
    e = _entry(client, a, rid, user_id=s.id).json()
    assert client.delete(f"{P}/records/{rid}/entries/{e['id']}", headers=auth(s)).status_code == 200
    assert client.get(f"{P}/records/{rid}", headers=auth(s)).status_code == 404


def test_sealed_is_final_and_amendments_are_new_versions(client, world):
    a, b, _s, _g = world
    rid = _sealed(client, world)
    first = _export(client, a, rid)
    view = client.get(f"{P}/records/{rid}", headers=auth(a)).json()
    eid = view["human_contributions"][0]["id"]
    assert client.delete(f"{P}/records/{rid}/entries/{eid}", headers=auth(a)).status_code == 422
    assert client.delete(f"{P}/records/{rid}", headers=auth(a)).status_code == 422
    new = client.post(f"{P}/records/{rid}/amend", headers=auth(a)).json()
    assert new["version"] == 2 and new["previous_id"] == rid and new["status"] == "draft"
    assert client.post(f"{P}/records/{rid}/amend", headers=auth(a)).json()["id"] == new["id"]
    waiting = [e for e in new["human_contributions"] if not e["confirmed"]]
    assert len(waiting) == 1
    client.post(f"{P}/entries/{waiting[0]['id']}/confirm", headers=auth(b))
    assert client.post(f"{P}/records/{new['id']}/seal", headers=auth(a)).status_code == 200
    second = _export(client, a, new["id"])
    assert json.loads(second["canonical"])["previous"]["content_sha256"] == first["content_sha256"]
    out = _verify(client, first)
    assert out["verdict"] == "unchanged" and out["superseded"] is True


def test_dates_drafts_and_group_list(client, db, world):
    a, b, _s, g = world
    rid = _record(client, a, group_id=g.id)
    assert _entry(client, a, rid, happened_at="soon").status_code == 422
    later = (utcnow() + timedelta(days=40)).date().isoformat()
    assert _entry(client, a, rid, happened_at=later).status_code == 422
    assert [r["id"] for r in client.get(f"{P}/records", headers=auth(b)).json()["records"]] == [rid]
    assert client.get(f"{P}/records/{rid}/export/record", headers=auth(a)).status_code == 422
    assert client.delete(f"{P}/records/{rid}", headers=auth(b)).status_code == 403
    assert client.delete(f"{P}/records/{rid}", headers=auth(a)).status_code == 200


def test_page_export_escapes(client, world):
    a = world[0]
    rid = _record(client, a, title="<script>x()</script>")
    _entry(client, a, rid, summary="<img src=x>")
    page = client.get(f"{P}/records/{rid}/export/page", headers=auth(a)).json()
    assert "<script>" not in page["html"] and "<img" not in page["html"] and "not sealed" in page["html"]


def test_deleting_the_starter_keeps_other_peoples_draft_entries(client, db, world):
    a, b, _s, _g = world
    _connect(db, a, b)
    rid = _record(client, a)
    _entry(client, a, rid)
    _entry(client, a, rid, user_id=b.id)
    api.delete_user_data(db, a.id)
    db.commit()
    view = client.get(f"{P}/records/{rid}", headers=auth(b)).json()
    assert view["is_creator"] and [e["name"] for e in view["human_contributions"]] == ["Ben"]
    assert api.export_user_data(db, b.id)["my_entries"]
