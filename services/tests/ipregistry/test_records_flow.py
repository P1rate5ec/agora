"""Records over HTTP: only people who say so are named, going public is a decision, a new file is a new version."""
from __future__ import annotations

import hashlib
import json

import pytest

from agora.core import events, groups
from agora.modules.ipregistry import api
from agora.modules.ipregistry.models import IPEvent, IPPerson, IPRecord, IPVersion
from agora.modules.moderation import service as mod
from agora.modules.notifications.models import NotificationItem
from agora.modules.seal.verify import verify_bundle
from tests.conftest import auth

H, H2 = (hashlib.sha256(x).hexdigest() for x in (b"v1", b"v2"))


def _call(client, method, who, path, body=None, status=200):
    r = client.request(method, f"/v1/ipregistry/{path}", headers=auth(who), json=body)
    assert r.status_code == status, r.text
    return r.json() if r.content else None


def _new(client, who, status=200, **kw):
    return _call(client, "POST", who, "records", {"kind": "code", "title": "Solver", "sha256": H, "license": "MIT", **kw}, status)


def _kinds(db, user):
    db.expire_all()
    return [n.kind for n in db.query(NotificationItem).filter_by(user_id=user.id) if n.kind.startswith("ipregistry")]


@pytest.fixture
def people(make_user):
    return make_user("Ada"), make_user("Bo"), make_user("Cy"), make_user("Out")


def test_contributors_are_named_only_after_they_say_yes(client, db, people):
    a, b, c, x = people
    r = _new(client, a, contributors=[{"user_id": b.id, "name": "Nobel Winner"}, {"user_id": c.id}, {"name": "Dr Paper"}, {"user_id": a.id}])
    rid = r["id"]
    assert [p["state"] for p in r["contributors"]] == ["waiting", "waiting", "named", "confirmed"]
    assert _kinds(db, b) == ["ipregistry.contributor_added"]
    _call(client, "PATCH", a, f"records/{rid}/visibility", {"visibility": "public", "acknowledge_disclosure": True})
    pub = _call(client, "GET", x, f"records/{rid}")
    assert [p["display_name"] for p in pub["contributors"]] == ["Dr Paper", "Ada"] and pub["waiting_contributors"] == 2
    assert b.id not in json.dumps(pub) and "Nobel" not in json.dumps(pub)
    seen = _call(client, "GET", b, f"records/{rid}")
    assert seen["my_answer_needed"] and [r["id"] for r in _call(client, "GET", b, "records/shared")["records"]] == [rid]
    _call(client, "POST", x, f"records/{rid}/confirm", status=403)
    _call(client, "POST", b, f"records/{rid}/confirm")
    pub = _call(client, "GET", x, f"records/{rid}")
    assert {"Bo"} <= {p["name"] for p in pub["contributors"]} and "Nobel" not in json.dumps(pub)
    _call(client, "POST", c, f"records/{rid}/leave", status=204)
    assert c.id not in json.dumps(_call(client, "GET", a, f"records/{rid}")["contributors"])
    assert _call(client, "GET", c, "records/shared")["records"] == []
    _call(client, "POST", a, f"records/{rid}/confirm", status=403)
    # editing the list keeps Bo's yes
    r = _call(client, "PATCH", a, f"records/{rid}", {"contributors": [{"user_id": b.id, "roles": ["Software"]}]})
    assert r["contributors"][0]["state"] == "confirmed"


def test_who_can_be_listed(client, db, people, make_user):
    a, b, _c, _x = people
    bot = make_user("Bot", is_agent=True)
    mod.block(db, b.id, a.id)
    db.commit()
    for uid in (b.id, bot.id, "nobody"):
        _new(client, a, 422, contributors=[{"user_id": uid, "name": "x"}])
    _new(client, a, 422, contributors=[{"name": "Same"}, {"name": "same"}])
    _new(client, bot, 403)


def test_going_public_is_a_decision(client, people):
    a, _b, _c, x = people
    _new(client, a, 409, visibility="public", acknowledge_disclosure=False)
    _new(client, a, 409, visibility="public", patent_safe=True)
    rid = _new(client, a, patent_safe=True)["id"]
    url = f"records/{rid}/visibility"
    r = _call(client, "PATCH", a, url, {"visibility": "public"}, 409)
    assert "patent" in r["detail"] and "not legal advice" in r["detail"]
    _call(client, "GET", x, f"records/{rid}", status=404)
    _call(client, "PATCH", a, url, {"visibility": "public", "acknowledge_disclosure": True})
    _call(client, "GET", x, f"records/{rid}")
    _call(client, "PATCH", a, url, {"visibility": "nowhere"}, 422)


def test_idea_fingerprint_is_not_shown_to_outsiders(client, db, people):
    a, _b, _c, x = people
    rid = _new(client, a, kind="idea", visibility="public", acknowledge_disclosure=True)["id"]
    pub = _call(client, "GET", x, f"records/{rid}")
    trail_text = client.get("/v1/ipregistry/public", headers=auth(x)).text + json.dumps(pub)
    assert pub["sha256"] is None and H not in trail_text and pub["timestamp"]["at"]
    assert api.records_for_hash(db, H, x.id) == [] and len(api.records_for_hash(db, H, a.id)) == 1


def test_versions(client, db, people):
    a, b, _c, _x = people
    rid = _new(client, a)["id"]
    _call(client, "POST", b, f"records/{rid}/versions", {"sha256": H2}, 404)
    _call(client, "POST", a, f"records/{rid}/versions", {"sha256": H}, 422)
    _call(client, "POST", a, f"records/{rid}/versions", {"sha256": "z" * 64}, 422)
    r = _call(client, "POST", a, f"records/{rid}/versions", {"sha256": H2, "note": "fixed a bug"})
    assert r["version"] == 2 and r["sha256"] == H2 and [v["sha256"] for v in r["versions"]] == [H, H2]
    ex = _call(client, "GET", a, f"records/{rid}/export")
    assert verify_bundle(ex["proof"], content=b"v2")["ok"] and verify_bundle(ex["earlier_proofs"][0]["proof"], content=b"v1")["ok"]
    assert [r["id"] for r in api.records_for_hash(db, H, a.id)] == [rid]  # still found by the earlier file


def test_edit_and_delete(client, db, people):
    a, b, _c, _x = people
    rid = _new(client, a, contributors=[{"user_id": b.id}])["id"]
    _call(client, "PATCH", b, f"records/{rid}", {"title": "mine"}, 404)
    _call(client, "PATCH", a, f"records/{rid}", {"license": "custom"}, 422)
    r = _call(client, "PATCH", a, f"records/{rid}", {"title": "New", "license": "custom", "license_text": "Ask me", "patent_safe": True})
    assert (r["title"], r["license_text"], r["patent_safe"], r["sha256"]) == ("New", "Ask me", True, H)
    _call(client, "DELETE", b, f"records/{rid}", status=404)
    _call(client, "DELETE", a, f"records/{rid}", status=204)
    _call(client, "GET", b, f"records/{rid}", status=404)
    db.expire_all()
    assert not any(db.query(m).count() for m in (IPRecord, IPVersion, IPPerson, IPEvent))


def test_public_search_hides_blocked_and_banned_owners(client, db, people):
    a, b, _c, x = people
    _new(client, a, title="Protein folding 100%", visibility="public", acknowledge_disclosure=True)
    other = _new(client, b, title="Protein maps", kind="dataset", license="CC-BY", visibility="public", acknowledge_disclosure=True)["id"]
    titles = lambda q: [r["title"] for r in _call(client, "GET", x, f"public?{q}")["records"]]
    assert titles("q=protein") == ["Protein maps", "Protein folding 100%"] and titles("q=100%25") == ["Protein folding 100%"]
    assert titles("kind=dataset") == titles("license=CC-BY-4.0") == titles("limit=1") == ["Protein maps"]
    assert titles("limit=1&offset=1") == ["Protein folding 100%"]
    mod.block(db, x.id, a.id)
    b.status = "banned"
    db.commit()
    assert titles("q=protein") == []
    _call(client, "GET", x, f"records/{other}", status=404)


def test_deal_on_a_record_keeps_the_maker_and_lets_the_buyer_read_it(client, db, people):
    a, b, _c, x = people
    rid = _new(client, a)["id"]
    first = api.record_transfer(db, rid, a.id, b.id, "deal1", None)
    assert api.record_transfer(db, rid, a.id, b.id, "deal1", None)["event_id"] == first["event_id"]
    with pytest.raises(ValueError):
        api.record_transfer(db, rid, b.id, x.id, "deal2", None)
    db.commit()
    seen = _call(client, "GET", b, f"records/{rid}")
    assert seen["owner_id"] == a.id and not seen["can_export"]
    _call(client, "GET", x, f"records/{rid}", status=404)
    assert "deal1" not in client.get("/v1/ipregistry/records/shared", headers=auth(b)).text


def test_works_with_the_other_modules_switched_off(client, people, monkeypatch):
    from agora.core.release_gate import FeatureUnavailable
    from agora.modules.ledger import api as ledger_api
    from agora.modules.seal import api as seal_api

    def off(*a, **k):
        raise FeatureUnavailable("seal")

    for m, f in ((seal_api, "seal_hash"), (seal_api, "get_seal"), (seal_api, "proof_bundle"), (ledger_api, "contributions_for")):
        monkeypatch.setattr(m, f, off)
    a, *_ = people
    r = _new(client, a, ledger_subject_id="p")
    assert r["seal_id"] is None and r["ledger_contributions"] == []
    assert _call(client, "GET", a, f"records/{r['id']}/export")["proof"] is None


def test_settings_and_deletion(client, db, people, monkeypatch):
    a, b, _c, _x = people
    assert _call(client, "GET", a, "settings")["titles_enabled"] is False
    monkeypatch.setenv("AGORA_FLAG_IP_TITLES", "1")
    assert _call(client, "GET", a, "settings")["titles_enabled"] is True
    rid = _new(client, a, contributors=[{"user_id": b.id, "roles": ["Software"]}])["id"]
    events.publish(db, "user.deleted", {"user_id": b.id})
    db.commit()
    c = _call(client, "GET", a, f"records/{rid}")["contributors"][0]
    assert c["user_id"] is None and c["name"] == "(deleted account)" and c["roles"] == ["Software"]
    assert api.export_user_data(db, b.id)["contributor_on"] == []


def test_group_view(client, db, people):
    a, b, _c, x = people
    g = groups.create_group(db, "Lab", a.id, [b.id])
    db.commit()
    rid = _new(client, a, visibility="group", group_id=g.id)["id"]
    assert _call(client, "GET", b, f"records/{rid}")["group_id"] == g.id
    _call(client, "GET", x, f"records/{rid}", status=404)
    groups.remove_member(db, g.id, b.id)
    db.commit()
    _call(client, "GET", b, f"records/{rid}", status=404)
