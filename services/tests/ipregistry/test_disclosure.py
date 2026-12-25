"""Nothing on the registry becomes public without the person saying they read the note about patents, and a public page
or a timeline never shows more, or other dates, than it should."""
from __future__ import annotations

import hashlib
from datetime import date, timedelta

import pytest

from agora.core import groups
from agora.core.ids import utcnow
from tests.conftest import auth

P = "/v1/ipregistry"
SHA = hashlib.sha256(b"file").hexdigest()
YES = {"acknowledge_disclosure": True}


@pytest.fixture(autouse=True)
def _flag(monkeypatch):
    monkeypatch.setenv("AGORA_FLAG_IP_TITLES", "1")


def _record(client, u, status=200, **over):
    r = client.post(f"{P}/records", json={"kind": "dataset", "title": "T", "sha256": SHA, "license": "MIT", **over}, headers=auth(u))
    assert r.status_code == status, r.text
    return r.json()


def _title(client, u, status=200, **over):
    r = client.post(f"{P}/titles", json={"item_kind": "dataset", "title": "T", "sha256": SHA, **over}, headers=auth(u))
    assert r.status_code == status, r.text
    return r.json()


def test_records_are_private_and_silence_is_not_a_yes(client, make_user):
    u = make_user()
    assert _record(client, u)["visibility"] == "private"
    assert "patent" in _record(client, u, 409, visibility="public")["detail"]
    rid = _record(client, u)["id"]
    assert client.patch(f"{P}/records/{rid}/visibility", json={"visibility": "public"}, headers=auth(u)).status_code == 409
    assert client.patch(f"{P}/records/{rid}/visibility", json={"visibility": "public", **YES}, headers=auth(u)).status_code == 200


def test_new_words_on_a_public_record_need_the_yes_again(client, make_user):
    u = make_user()
    rid = _record(client, u, visibility="public", **YES)["id"]
    for change in ({"description": "The trick is X"}, {"title": "X does it"}, {"license": "custom", "license_text": "Only X"}):
        assert client.patch(f"{P}/records/{rid}", json=change, headers=auth(u)).status_code == 409
        assert client.patch(f"{P}/records/{rid}", json={**change, **YES}, headers=auth(u)).status_code == 200
    assert client.patch(f"{P}/records/{rid}", json={"patent_safe": True, "title": "X does it"}, headers=auth(u)).status_code == 200


def test_titles_too_and_every_owner_who_agrees_says_it(client, make_user):
    a, b = make_user(), make_user()
    assert _title(client, a)["visibility"] == "private"
    _title(client, a, 409, visibility="public")
    t = _title(client, a, owners=[{"user_id": a.id, "share_bps": 5000}, {"user_id": b.id, "share_bps": 5000}])
    assert client.post(f"{P}/titles/{t['id']}/cosign", headers=auth(b)).status_code == 200
    assert client.patch(f"{P}/titles/{t['id']}", json={"visibility": "public"}, headers=auth(a)).status_code == 409
    c = client.patch(f"{P}/titles/{t['id']}", json={"visibility": "public", **YES}, headers=auth(a)).json()["change"]
    assert client.post(f"{P}/changes/{c['id']}/agree", headers=auth(b)).status_code == 409
    assert client.post(f"{P}/changes/{c['id']}/agree", json=YES, headers=auth(b)).status_code == 200
    r = client.patch(f"{P}/titles/{t['id']}", json={"title": "New words"}, headers=auth(a))
    assert r.status_code == 409
    assert client.patch(f"{P}/titles/{t['id']}", json={"title": "New words", **YES}, headers=auth(a)).status_code == 200


def test_a_backdated_ledger_entry_cannot_move_up_the_timeline(client, make_user, make_group):
    u = make_user()
    g = make_group(u)
    old = (date.today() - timedelta(days=4000)).isoformat()
    r = client.post("/v1/ledger/contributions", json={"group_id": g.id, "subject_id": "proj", "kind": "idea", "date": old}, headers=auth(u))
    assert r.status_code == 201 and r.json()["date"] == old and r.json()["logged_at"][:10] >= (utcnow().date() - timedelta(days=1)).isoformat()
    rec = _record(client, u, ledger_subject_kind="project", ledger_subject_id="proj")
    trail = client.get(f"{P}/items/{rec['id']}/trail", headers=auth(u)).json()["trail"]
    row = next(x for x in trail if x["source"] == "ledger")
    assert row["at"][:4] == str(utcnow().year) and row["ref"]["stated_date"] == old


def test_history_does_not_name_a_private_source_to_group_members(client, make_user, make_group):
    a, b = make_user(), make_user()
    g = make_group(a, b)
    secret = _title(client, a, title="Secret parent")["id"]
    t = _title(client, a, group_id=g.id)["id"]
    e = client.post(f"{P}/titles/{t}/derived-from", json={"parent_title_id": secret}, headers=auth(a))
    assert e.status_code == 200
    for path in (f"titles/{t}", f"titles/{t}/history", f"items/{t}/trail", f"items/{t}/trail/export"):
        r = client.get(f"{P}/{path}", headers=auth(b))
        assert r.status_code == 200 and secret not in r.text, path
        assert secret in client.get(f"{P}/{path}", headers=auth(a)).text or path.startswith("items") or path.endswith("export")


@pytest.fixture
def make_group(db):
    def make(*people):
        g = groups.create_group(db, "Lab", people[0].id)
        for p in people[1:]:
            groups.add_member(db, g.id, p.id)
        db.commit()
        return g
    return make
