"""Agreements end to end over HTTP: nobody signs a text they did not see, and nothing gets stuck or comes back to life."""
from __future__ import annotations

import hashlib
import json

import pytest

from agora.core import events, groups
from agora.modules.ledger import agreement_text
from agora.modules.notifications.models import NotificationItem
from agora.modules.seal import api as seal_api
from tests.conftest import auth


@pytest.fixture
def lab(db, make_user):
    a, b, c = make_user("Ada"), make_user("Bo"), make_user("Cy")
    g = groups.create_group(db, "Lab", a.id, [b.id, c.id])
    db.commit()
    return a, b, c, g


def _post(client, who, path, body=None, status=200):
    r = client.post(f"/v1/ledger/{path}", headers=auth(who), json=body or {})
    assert r.status_code == status, r.text
    return r.json()


def _get(client, who, path, status=200):
    r = client.get(f"/v1/ledger/{path}", headers=auth(who))
    assert r.status_code == status, r.text
    return r.json()


def _sign(client, who, aid, status=200):
    a = _get(client, who, f"agreements/{aid}")
    text = next(v["content_sha256"] for v in a["versions"] if v["version"] == a["current_version"])
    return _post(client, who, f"agreements/{aid}/sign", {"content_sha256": text}, status)


def _new(client, a, g, **kw):
    return _post(client, a, "agreements", {"group_id": g.id, **kw}, 201)["id"]


def _signed(client, lab, **kw):
    a, b, c, g = lab
    aid = _new(client, a, g, **kw)
    _post(client, a, f"agreements/{aid}/propose")
    for u in (a, b, c):
        last = _sign(client, u, aid)
    assert last["activated"]
    return aid


def _kinds(db, user):
    db.expire_all()
    return [n.kind for n in db.query(NotificationItem).filter_by(user_id=user.id) if n.kind.startswith("ledger")]


def test_whole_life(client, db, lab):
    a, b, c, g = lab
    aid = _new(client, a, g, title="Deep study", sections={"goals": "Finish by May", "x_Budget": "Split evenly"},
               authorship_order=[b.id, a.id])
    draft = _get(client, b, f"agreements/{aid}")
    assert draft["versions"][0]["sections"]["x_Budget"] == "Split evenly" and draft["people"][b.id] == "Bo"
    _post(client, a, f"agreements/{aid}/propose")
    assert _kinds(db, b) == ["ledger.agreement_proposed"] and _kinds(db, a) == []
    seen = _get(client, b, f"agreements/{aid}")
    assert seen["my_turn"]
    digest = seen["versions"][0]["content_sha256"]
    _post(client, b, f"agreements/{aid}/sign", {"content_sha256": "0" * 64}, 409)
    _post(client, b, f"agreements/{aid}/sign", {"version": 1, "content_sha256": digest})
    assert _get(client, b, f"agreements/{aid}")["my_turn"] is False
    # Cy asks for changes: everyone starts over
    back = _post(client, c, f"agreements/{aid}/withdraw", {"reason": "add me as an author"})
    assert back["status"] == "draft" and back["versions"][0]["signed_by"] == []
    assert back["versions"][0]["returned"]["reason"] == "add me as an author" and "ledger.agreement_returned" in _kinds(db, b)
    r = client.patch(f"/v1/ledger/agreements/{aid}", headers=auth(a), json={"authorship_order": [b.id, a.id, c.id], "base_sha256": "1" * 64})
    assert r.status_code == 409
    base = back["versions"][0]["content_sha256"]
    r = client.patch(f"/v1/ledger/agreements/{aid}", headers=auth(a), json={"authorship_order": [b.id, a.id, c.id],
                                                                           "sections": {"x_Budget": ""}, "base_sha256": base})
    assert r.status_code == 200 and "x_Budget" not in r.json()["versions"][0]["sections"]
    _post(client, a, f"agreements/{aid}/propose")
    for u in (a, b, c):
        done = _sign(client, u, aid)
    assert done["activated"] and _kinds(db, a)[-1] == "ledger.agreement_active"
    v = done["agreement"]["versions"][0]
    doc = _get(client, c, f"agreements/{aid}/versions/1/document")
    assert "Finish by May" in doc["content"] and "- Cy: signed" in doc["content"] and "not legal advice" in doc["content"]
    assert hashlib.sha256(doc["sealed_text"].encode()).hexdigest() == v["sha256"] == doc["sha256"]
    assert json.loads(doc["sealed_text"])["sections"]["goals"] == "Finish by May"
    assert seal_api.verify_payload(db, v["seal_id"], doc["sealed_text"].encode())
    # signed text cannot change
    assert client.patch(f"/v1/ledger/agreements/{aid}", headers=auth(a), json={"sections": {"goals": "x"}}).status_code == 409
    _post(client, a, f"agreements/{aid}/withdraw", status=409)
    # amend: compare, old stays in force
    _post(client, b, f"agreements/{aid}/amend", {"change_note": "new date"})
    assert client.patch(f"/v1/ledger/agreements/{aid}", headers=auth(a), json={"title": "Other"}).status_code == 409
    client.patch(f"/v1/ledger/agreements/{aid}", headers=auth(b), json={"sections": {"goals": "Finish by June"}})
    d = _get(client, a, f"agreements/{aid}/diff?old=1&new=2")
    assert d["sections"] == [{"key": "goals", "label": "Goals", "lines": [{"op": "removed", "text": "Finish by May"},
                                                                         {"op": "added", "text": "Finish by June"}]}]
    assert _get(client, a, f"agreements/{aid}")["active_version"] == 1
    _get(client, a, f"agreements/{aid}/diff?old=1&new=9", 400)
    ended = _post(client, c, f"agreements/{aid}/end", {"reason": "done"})
    assert ended["status"] == "ended" and ended["end_reason"] == "done" and ended["versions"][1]["status"] == "withdrawn"
    for path in ("end", "propose", "sign", "amend", "withdraw"):
        _post(client, a, f"agreements/{aid}/{path}", status=409)


def test_an_ended_proposal_cannot_be_signed_into_force(client, lab):
    a, b, _c, g = lab
    aid = _new(client, a, g)
    _post(client, a, f"agreements/{aid}/propose")
    _sign(client, a, aid)
    _post(client, b, f"agreements/{aid}/end")
    _post(client, b, f"agreements/{aid}/sign", status=409)
    assert _get(client, b, f"agreements/{aid}")["status"] == "ended"


def test_only_people_in_the_agreement_can_end_or_return_it(client, db, lab, make_user):
    a, b, _c, g = lab
    aid = _signed(client, lab)
    new = make_user("New")
    groups.add_member(db, g.id, new.id)
    db.commit()
    seen = _get(client, new, f"agreements/{aid}")
    assert seen["can_end"] is False and seen["membership_changes"] == {"joined": [new.id], "left": []}
    _post(client, new, f"agreements/{aid}/end", status=403)
    _post(client, a, f"agreements/{aid}/amend")
    _post(client, a, f"agreements/{aid}/propose")
    v = _get(client, new, f"agreements/{aid}")["versions"][1]
    assert new.id in v["parties"]  # the new person is asked to sign the next version
    other = _new(client, a, g)
    _post(client, b, f"agreements/{other}/end", status=403)  # someone else's draft
    _post(client, a, f"agreements/{other}/end")


def test_leaving_while_waiting_for_signatures_does_not_block_the_rest(client, db, lab):
    a, b, c, g = lab
    aid = _new(client, a, g)
    _post(client, a, f"agreements/{aid}/propose")
    _sign(client, a, aid)
    _sign(client, b, aid)
    groups.remove_member(db, g.id, c.id)
    db.commit()
    seen = _get(client, a, f"agreements/{aid}")
    assert seen["status"] == "draft" and seen["versions"][0]["returned"]["by"] is None
    assert "ledger.agreement_returned" in _kinds(db, b)
    _post(client, a, f"agreements/{aid}/propose")
    _sign(client, a, aid)
    assert _sign(client, b, aid)["activated"]
    _get(client, c, f"agreements/{aid}", 403)  # never signed, so nothing to keep


def test_former_member_keeps_what_they_signed_and_nothing_newer(client, db, lab):
    a, _b, c, g = lab
    aid = _signed(client, lab)
    groups.remove_member(db, g.id, c.id)
    db.commit()
    _post(client, a, f"agreements/{aid}/amend", {"change_note": "secret plan"})
    seen = _get(client, c, f"agreements/{aid}")
    assert [v["version"] for v in seen["versions"]] == [1] and seen["former_member"] and "secret plan" not in str(seen)
    assert [x["id"] for x in _get(client, c, "agreements/signed")] == [aid]
    _get(client, c, f"agreements/{aid}/versions/1/document")
    _get(client, c, f"agreements/{aid}/versions/2/document", 400)
    for path in ("end", "sign", "amend", "withdraw"):
        _post(client, c, f"agreements/{aid}/{path}", status=403)
    assert _get(client, a, f"agreements/{aid}")["membership_changes"]["left"] == [c.id]
    # the authorship order may keep the person who left
    r = client.patch(f"/v1/ledger/agreements/{aid}", headers=auth(a), json={"authorship_order": [a.id]})
    assert r.status_code == 200


def test_permissions(client, db, lab, make_user):
    _a, _b, _c, g = lab
    out, bot, young = make_user("Out"), make_user("Bot", is_agent=True), make_user("Young", adult_confirmed=False)
    aid = _signed(client, lab)
    for path in (f"agreements/{aid}", f"agreements/{aid}/diff?old=1&new=1", f"agreements/{aid}/versions/1/document",
                 f"groups/{g.id}/agreements", "agreements/no-such-id"):
        _get(client, out, path, 403)  # an unknown id looks the same as someone else's
    for path in ("sign", "propose", "end", "amend", "withdraw"):
        for who in (out, bot):
            _post(client, who, f"agreements/{aid}/{path}", status=403)
    _post(client, bot, "agreements", {"group_id": g.id}, 403)
    groups.add_member(db, g.id, young.id)
    db.commit()
    _post(client, young, f"agreements/{aid}/sign", status=403)


def test_text_limits_are_refused_not_cut(client, db, lab, make_user):
    a, _b, _c, g = lab
    long = "x" * (agreement_text.MAX_SECTION + 1)
    for sections in ({"goals": long}, {"nope": "x"}, {"x_": "x"}, {"x_" + "t" * 90: "x"}, {f"x_{i}": "x" for i in range(11)}):
        _post(client, a, "agreements", {"group_id": g.id, "sections": sections}, 400)
    out, bot = make_user("Out"), make_user("Bot", is_agent=True)
    g.ai_policy = "read"
    groups.add_member(db, g.id, bot.id)
    db.commit()
    for who in (out, bot):
        _post(client, a, "agreements", {"group_id": g.id, "authorship_order": [who.id]}, 400)
    alone = groups.create_group(db, "Solo", a.id)
    db.commit()
    _post(client, a, f"agreements/{_new(client, a, alone)}/propose", status=400)


def test_archived_group_is_read_only(client, db, lab):
    a, _b, _c, g = lab
    aid = _signed(client, lab)
    groups.get_group(db, g.id).status = "archived"
    db.commit()
    _get(client, a, f"agreements/{aid}")
    _post(client, a, f"agreements/{aid}/amend", status=409)
    _post(client, a, "contributions", {"group_id": g.id, "subject_id": "p", "kind": "idea"}, 409)


def test_deleted_member_keeps_signature_without_name(client, db, lab):
    a, b, c, _g = lab
    aid = _signed(client, lab)
    c.status = "deleted"
    events.publish(db, "user.deleted", {"user_id": c.id})
    db.commit()
    seen = _get(client, a, f"agreements/{aid}")
    assert seen["people"][c.id] == "Former member" and c.id in seen["versions"][0]["signed_by"]
    assert "Former member: signed" in _get(client, b, f"agreements/{aid}/versions/1/document")["content"]


def test_seal_failure_does_not_lose_the_last_signature(client, lab, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("down")

    monkeypatch.setattr(seal_api, "seal_payload", boom)
    a, _b, _c, _g = lab
    v = _get(client, a, f"agreements/{_signed(client, lab)}")["versions"][0]
    assert v["status"] == "active" and v["seal_id"] is None and len(v["sha256"]) == 64


def test_nobody_signs_without_naming_the_text_they_read(client, lab):
    a, _b, _c, g = lab
    aid = _new(client, a, g)
    _post(client, a, f"agreements/{aid}/propose")
    for body in ({}, {"version": 1}, {"content_sha256": ""}):
        r = _post(client, a, f"agreements/{aid}/sign", body, 400)
        assert "content_sha256" in r["detail"]
    assert _get(client, a, f"agreements/{aid}")["versions"][0]["signed_by"] == []


def test_someone_who_left_reads_what_they_signed_and_not_how_it_ended(client, db, lab):
    a, b, c, g = lab
    aid = _signed(client, lab)
    groups.remove_member(db, g.id, c.id)
    db.commit()
    _post(client, a, f"agreements/{aid}/end", {"reason": "Bo and I start a company"})
    seen = _get(client, c, f"agreements/{aid}")
    assert seen["status"] == "ended" and seen["end_reason"] == "" and seen["ended_by"] is None
    assert "company" not in client.get("/v1/ledger/agreements/signed", headers=auth(c)).text
    assert _get(client, b, f"agreements/{aid}")["end_reason"] == "Bo and I start a company"
