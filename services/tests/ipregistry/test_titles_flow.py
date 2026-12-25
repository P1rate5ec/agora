"""Titles over HTTP: claims, answers, objections, changes that need everyone, and what outsiders see."""
from __future__ import annotations

import hashlib
import json

import pytest

from agora.core import events, groups
from agora.modules.ipregistry import api
from agora.modules.ipregistry.models import IPTitle
from agora.modules.notifications.models import NotificationItem
from tests.conftest import auth

H, H2 = (hashlib.sha256(x).hexdigest() for x in (b"v1", b"v2"))


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.setenv("AGORA_FLAG_IP_TITLES", "1")


@pytest.fixture
def people(make_user):
    return make_user("Ada"), make_user("Bo"), make_user("Cy"), make_user("Out")


def _call(client, method, who, path, body=None, status=200):
    r = client.request(method, f"/v1/ipregistry/{path}", headers=auth(who), json=body)
    assert r.status_code == status, r.text
    return r.json() if r.content else None


def _new(client, a, b=None, status=200, **kw):
    owners = [{"user_id": a.id, "share_bps": 6000}, {"user_id": b.id, "share_bps": 4000}] if b else [{"user_id": a.id, "share_bps": 10000}]
    return _call(client, "POST", a, "titles", {"item_kind": "dataset", "title": "Atlas", "sha256": H, "owners": owners, **kw}, status)


def _shares(t):
    return {o["user_id"]: o["share_bps"] for o in t["owners"]}


def _kinds(db, user):
    db.expire_all()
    return [n.kind for n in db.query(NotificationItem).filter_by(user_id=user.id) if n.kind.startswith("ipregistry")]


def test_cosign_leave_and_versions(client, db, people):
    a, b, c, x = people
    tid = _new(client, a, b, contributor_ids=[c.id])["id"]
    assert _kinds(db, b) == _kinds(db, c) == ["ipregistry.cosign_requested"]
    mine = _call(client, "GET", b, "titles")["titles"]
    assert [t["id"] for t in mine] == [tid] and mine[0]["my_answer_needed"]
    _call(client, "POST", b, f"titles/{tid}/cosign")
    _call(client, "POST", c, f"titles/{tid}/leave", status=204)
    t = _call(client, "GET", a, f"titles/{tid}")
    assert t["status"] == "confirmed" and t["contributor_ids"] == []
    _call(client, "GET", c, f"titles/{tid}", status=404)
    _call(client, "POST", x, f"titles/{tid}/versions", {"sha256": H2}, 404)
    t = _call(client, "POST", a, f"titles/{tid}/versions", {"sha256": H2, "note": "bigger"})
    assert t["version"] == 2 and t["status"] == "asserted" and t["awaiting_cosign"] == [b.id]  # Bo signed the old file
    _call(client, "POST", b, f"titles/{tid}/leave", status=204)
    assert _shares(_call(client, "GET", a, f"titles/{tid}")) == {a.id: 10000}
    _call(client, "POST", a, f"titles/{tid}/leave", status=409)


def test_public_page_names_only_who_confirmed(client, db, people):
    a, b, c, x = people
    parent = _new(client, a, title="Secret source")["id"]
    t = _new(client, a, b, contributor_ids=[c.id], ownership_basis="We made it")
    tid = t["id"]
    _call(client, "POST", a, f"titles/{tid}/derived-from", {"parent_title_id": parent, "evidence": ["mail from X"], "consent_ref": "patient-form-7"})
    _call(client, "GET", x, f"titles/{tid}", status=404)
    _call(client, "PATCH", a, f"titles/{tid}", {"visibility": "public", "acknowledge_disclosure": False}, 409)
    r = _call(client, "PATCH", a, f"titles/{tid}", {"visibility": "public", "acknowledge_disclosure": True})
    assert r["change"]["status"] == "done" and "ipregistry.title_public" in _kinds(db, b)
    pub = _call(client, "GET", x, f"titles/{tid}")
    everything = json.dumps([pub, _call(client, "GET", x, f"titles/{tid}/history"), _call(client, "GET", x, f"items/{tid}/trail"),
                             _call(client, "GET", x, f"items/{tid}/trail/export"), _call(client, "GET", x, "titles/public?q=atlas")])
    for secret in (b.id, c.id, "Bo", "Cy", "patient-form-7", "mail from X", "Secret source", parent, t["seal_id"]):
        assert secret not in everything, secret
    assert pub["awaiting_count"] == 2 and pub["derived_from"][0]["has_consent_record"]
    assert [o["display_name"] for o in pub["owners"]] == ["Ada", "Someone who has not confirmed yet"]
    _call(client, "POST", b, f"titles/{tid}/cosign")
    assert "Bo" in json.dumps(_call(client, "GET", x, f"titles/{tid}"))


def test_publishing_needs_the_owners_who_cosigned(client, people):
    a, b, _c, x = people
    tid = _new(client, a, b)["id"]
    _call(client, "POST", b, f"titles/{tid}/cosign")
    r = _call(client, "PATCH", a, f"titles/{tid}", {"visibility": "public", "acknowledge_disclosure": True})
    assert r["visibility"] == "private" and r["change"]["status"] == "open"
    _call(client, "GET", x, f"titles/{tid}", status=404)
    _call(client, "POST", b, f"changes/{r['change']['id']}/agree", {"acknowledge_disclosure": True})
    _call(client, "GET", x, f"titles/{tid}")


def test_transfer_needs_both_and_gives_up_control(client, db, people, make_user):
    a, b, _c, x = people
    tid = _new(client, a)["id"]
    young = make_user("Young", adult_confirmed=False)
    for body, code in (({"to_user_id": b.id, "share_bps": 10001}, 422), ({"to_user_id": a.id, "share_bps": 10}, 422),
                       ({"to_user_id": "nobody", "share_bps": 10}, 422), ({"to_user_id": b.id, "share_bps": 0}, 422)):
        _call(client, "POST", a, f"titles/{tid}/transfers", body, code)
    ch = _call(client, "POST", a, f"titles/{tid}/transfers", {"to_user_id": b.id, "share_bps": 4000})
    assert ch["status"] == "open" and _shares(_call(client, "GET", a, f"titles/{tid}")) == {a.id: 10000}
    offers = _call(client, "GET", b, "changes")["changes"]
    assert offers[0]["my_answer_needed"] and offers[0]["item"]["title"] == "Atlas"
    _call(client, "POST", x, f"changes/{ch['id']}/agree", status=404)
    _call(client, "POST", young, f"changes/{ch['id']}/agree", status=403)
    assert _call(client, "POST", b, f"changes/{ch['id']}/agree")["status"] == "done"
    _call(client, "POST", b, f"changes/{ch['id']}/agree", status=409)
    assert _shares(_call(client, "GET", b, f"titles/{tid}")) == {a.id: 6000, b.id: 4000}
    rest = _call(client, "POST", a, f"titles/{tid}/transfers", {"to_user_id": b.id, "share_bps": 6000})
    _call(client, "POST", b, f"changes/{rest['id']}/agree")
    t = _call(client, "GET", b, f"titles/{tid}")
    assert _shares(t) == {b.id: 10000} and t["status"] == "confirmed"
    _call(client, "POST", a, f"titles/{tid}/terms", {"licence_key": "MIT"}, 403)  # sold: no longer theirs to decide
    _call(client, "DELETE", a, f"titles/{tid}", status=409)
    no = _call(client, "POST", b, f"titles/{tid}/transfers", {"to_user_id": x.id, "share_bps": 1})
    assert _call(client, "POST", x, f"changes/{no['id']}/refuse")["status"] == "declined"


def test_owner_and_term_changes_need_cosigned_owners(client, people):
    a, b, c, _x = people
    tid = _new(client, a, b)["id"]
    _call(client, "POST", b, f"titles/{tid}/cosign")
    first = _call(client, "POST", a, f"titles/{tid}/terms", {"licence_key": "research-only"})
    assert first["change"]["status"] == "open" and "licence_key" not in first
    _call(client, "POST", a, f"titles/{tid}/terms", {"licence_key": "MIT"}, 409)
    _call(client, "POST", b, f"changes/{first['change']['id']}/agree")
    terms = _call(client, "GET", b, f"titles/{tid}")["terms"]
    assert terms["licence_key"] == "research-only" and "not been drafted or checked by a lawyer" in terms["text"]
    _call(client, "POST", a, f"titles/{tid}/terms", {"licence_key": "MIT", "expires_on": "2020-01-01"}, 422)
    # two proposals against the same owners: once one is applied the other is outdated, not half applied
    owners = _call(client, "POST", a, f"titles/{tid}/owners", {"owners": [{"user_id": a.id, "share_bps": 5000}, {"user_id": c.id, "share_bps": 5000}]})
    gift = _call(client, "POST", b, f"titles/{tid}/transfers", {"to_user_id": c.id, "share_bps": 100})
    assert _call(client, "POST", b, f"changes/{owners['id']}/agree")["status"] == "done"
    assert _call(client, "POST", c, f"changes/{gift['id']}/agree")["status"] == "outdated"
    t = _call(client, "GET", a, f"titles/{tid}")
    assert _shares(t) == {a.id: 5000, c.id: 5000} and t["awaiting_cosign"] == [c.id]
    _call(client, "GET", b, f"titles/{tid}", status=404)


def test_disputes_open_close_and_block_transfers(client, db, people):
    a, b, _c, x = people
    tid = _new(client, a, b, visibility="public", acknowledge_disclosure=True)["id"]
    _call(client, "POST", x, f"titles/{tid}/dispute", {"statement": "mine"}, 403)
    _call(client, "POST", x, f"titles/{tid}/objections", {"statement": "I published this in 2019"})
    _call(client, "POST", x, f"titles/{tid}/objections", {"statement": "again"}, 409)
    assert _call(client, "GET", a, f"titles/{tid}")["status"] == "asserted"  # a stranger cannot brand it as disputed
    assert "I published this in 2019" in json.dumps(_call(client, "GET", a, f"titles/{tid}/history"))
    t = _call(client, "POST", b, f"titles/{tid}/dispute", {"statement": "I made all of it"})
    assert t["status"] == "disputed" and t["i_object"] and t["dispute_id"]
    _call(client, "POST", b, f"titles/{tid}/dispute", {"statement": "again"}, 409)
    assert "I made all" not in json.dumps(_call(client, "GET", x, f"titles/{tid}/history"))
    _call(client, "POST", a, f"titles/{tid}/transfers", {"to_user_id": x.id, "share_bps": 10}, 409)
    with pytest.raises(ValueError):
        api.record_transfer(db, tid, a.id, x.id, "deal", None)
    db.rollback()  # the refused transfer ends like a failed request: the row lock (Postgres) is released
    _call(client, "POST", a, f"titles/{tid}/dispute/withdraw", status=409)
    t = _call(client, "POST", b, f"titles/{tid}/dispute/withdraw")
    assert t["status"] == "asserted" and not t["i_object"]
    # settled by the dispute process
    did = _call(client, "POST", b, f"titles/{tid}/dispute", {"statement": "still"})["dispute_id"]
    ev = {"dispute_id": did, "subject_kind": "ipregistry_title", "subject_id": tid}
    events.publish(db, "governance.dispute_resolved", {**ev, "resolved": False, "outcome": "no_agreement"})
    db.commit()
    assert _call(client, "GET", a, f"titles/{tid}")["status"] == "disputed"
    events.publish(db, "governance.dispute_resolved", {**ev, "resolved": True, "outcome": "mediated"})
    db.commit()
    assert _call(client, "GET", a, f"titles/{tid}")["status"] == "asserted"


def test_dispute_works_with_governance_off(client, people, monkeypatch):
    from agora.core.release_gate import FeatureUnavailable
    from agora.modules.governance import api as gov

    def off(*a, **k):
        raise FeatureUnavailable("governance")

    monkeypatch.setattr(gov, "open_dispute", off)
    a, b, _c, _x = people
    tid = _new(client, a, b)["id"]
    assert _call(client, "POST", b, f"titles/{tid}/dispute", {"statement": "no"})["status"] == "disputed"
    assert _call(client, "POST", b, f"titles/{tid}/dispute/withdraw")["status"] == "asserted"


def test_sources(client, people):
    a, b, _c, _x = people
    one, two, theirs = _new(client, a)["id"], _new(client, a, title="Two")["id"], _new(client, b)["id"]
    url = f"titles/{one}/derived-from"
    e = _call(client, "POST", a, url, {"parent_title_id": two})
    _call(client, "POST", a, url, {"parent_title_id": two}, 409)
    _call(client, "POST", a, f"titles/{two}/derived-from", {"parent_title_id": one}, 422)  # a circle
    _call(client, "POST", a, url, {"parent_title_id": theirs}, 404)
    _call(client, "POST", a, url, {"external": {"name": "x", "url": "javascript:alert(1)"}}, 422)
    _call(client, "DELETE", b, f"{url}/{e['id']}", status=404)
    _call(client, "DELETE", a, f"titles/{two}", status=409)  # another item is built on it
    _call(client, "DELETE", a, f"{url}/{e['id']}", status=204)
    assert _call(client, "GET", a, f"titles/{one}")["derived_from"] == []
    _call(client, "DELETE", a, f"titles/{two}", status=204)
    _call(client, "GET", a, f"titles/{two}", status=404)


def test_group_sees_group_titles_only(client, db, people):
    a, b, _c, x = people
    g = groups.create_group(db, "Lab", a.id, [b.id])
    db.commit()
    shared = _new(client, a, group_id=g.id)["id"]
    private = _new(client, a, group_id=g.id, visibility="private")["id"]
    assert [t["id"] for t in _call(client, "GET", b, f"groups/{g.id}/titles")["titles"]] == [shared]
    _call(client, "GET", b, f"titles/{private}", status=404)
    _call(client, "GET", x, f"groups/{g.id}/titles", status=404)
    _new(client, a, status=422, visibility="group")


def test_silence_of_a_deleted_member_is_not_a_yes(client, db, people):
    a, b, _c, _x = people
    tid = _new(client, a, b)["id"]
    ch = _call(client, "POST", a, f"titles/{tid}/transfers", {"to_user_id": b.id, "share_bps": 5})
    api.delete_user_data(db, b.id)
    db.commit()
    _call(client, "POST", a, f"titles/{tid}/cosign")
    t = _call(client, "GET", a, f"titles/{tid}")
    assert t["status"] == "asserted" and t["owners"][1]["name"] == "(deleted account)"
    assert _call(client, "GET", a, f"titles/{tid}/changes")["changes"][0]["status"] == "outdated"
    assert b.id not in json.dumps(db.get(IPTitle, tid).owners) and ch["id"]


def test_agents_only_read(client, db, people, make_user):
    a, b, _c, _x = people
    bot = make_user("Bot", is_agent=True)
    tid = _new(client, a, b, visibility="public", acknowledge_disclosure=True)["id"]
    _call(client, "GET", bot, f"titles/{tid}")
    for path in ("cosign", "leave", "dispute", "objections", "terms", "transfers", "owners", "versions", "derived-from"):
        _call(client, "POST", bot, f"titles/{tid}/{path}", {}, 403)


def test_deal_twice_moves_once(db, people):
    a, b, _c, _x = people
    t = api.create_title(db, a.id, "dataset", "D", H)
    one = api.record_transfer(db, t["id"], a.id, b.id, "deal1", None)
    assert api.record_transfer(db, t["id"], a.id, b.id, "deal1", None)["event_id"] == one["event_id"]
    assert api.get_record(db, t["id"], b.id)["title"] == "D" and api.get_record(db, t["id"], "someone") is None
