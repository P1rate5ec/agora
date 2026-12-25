"""Approval of the exact words, people who must be asked, taking down, AI consent, deletion and export."""
from __future__ import annotations

import json

import pytest

from agora.core import events, groups
from agora.modules.makingof import api, drafting, service
from agora.modules.makingof.models import MakingofStory
from tests.conftest import auth


@pytest.fixture
def world(db, make_user):
    ada, alan, mere = make_user("Ada Lovett"), make_user("Alan Turner"), make_user("Mere Quist")
    g = groups.create_group(db, "Tide Lab", ada.id, [alan.id, mere.id], ai_policy="read")
    from agora.modules.agents import runtime
    from agora.modules.ledger import api as ledger

    for u in (ada, alan):
        runtime.get_settings_row(db, u.id).ai_opt_in = True
    ledger.log_contribution(db, g.id, "p1", ada.id, "idea", "first idea about tides")
    ledger.log_contribution(db, g.id, "p1", alan.id, "code", "wrote the pipeline")
    db.commit()
    return type("W", (), {"ada": ada, "alan": alan, "mere": mere, "g": g})


def cite_all(fake_llm):
    def respond(system, messages):
        rows = [ln for ln in messages[-1]["content"].splitlines() if ln.startswith("T")]
        return json.dumps([{"text": "A step happened.", "refs": [ln.split(" | ")[0]]} for ln in rows])

    fake_llm.responder = respond


def new(client, w, user=None):
    r = client.post("/v1/makingof/stories", headers=auth(user or w.ada), json={"group_id": w.g.id, "subject_id": "p1"})
    assert r.status_code == 201, r.text
    return r.json()


def all_refs(story):
    return [r for c in story["claims"] for r in c["refs"]]


def get(client, user, sid):
    return client.get(f"/v1/makingof/stories/{sid}", headers=auth(user)).json()


def act(client, user, sid, verb, **body):
    if verb in ("approve", "publish"):
        body.setdefault("version", get(client, user, sid)["version"])
    return client.post(f"/v1/makingof/stories/{sid}/{verb}", headers=auth(user), json=body)


def publish(client, w, sid):
    for u in (w.ada, w.alan):
        assert act(client, u, sid, "approve").status_code == 200
    r = act(client, w.ada, sid, "publish")
    assert r.status_code == 200, r.text
    return r.json()


def test_approval_is_for_the_words_that_were_read(client, world, fake_llm):
    cite_all(fake_llm)
    w = world
    s = new(client, w)
    old = s["version"]
    client.put(f"/v1/makingof/stories/{s['id']}/claims", headers=auth(w.ada),
               json={"claims": [{"text": "New words.", "refs": all_refs(s)}]})
    r = client.post(f"/v1/makingof/stories/{s['id']}/approve", headers=auth(w.alan), json={"version": old})
    assert r.status_code == 409 and "changed" in r.json()["detail"]
    r = client.put(f"/v1/makingof/stories/{s['id']}/claims", headers=auth(w.ada),
                   json={"claims": [{"text": "x", "refs": ["T1"]}], "version": old})
    assert r.status_code == 409


def test_everyone_named_in_the_words_must_approve(client, world, fake_llm):
    cite_all(fake_llm)
    w = world
    s = new(client, w)
    assert set(s["required_approvers"]) == {w.ada.id, w.alan.id}
    ref = s["claims"][0]["refs"]
    out = client.put(f"/v1/makingof/stories/{s['id']}/claims", headers=auth(w.ada),
                     json={"claims": [{"text": "Mere said it would never work.", "refs": ref}]}).json()
    assert w.mere.id in out["required_approvers"]
    mine = client.get("/v1/notifications", headers=auth(w.mere)).json()["items"]
    assert any(n["kind"] == "makingof.approval" and n["data"]["story_id"] == s["id"] for n in mine)


def test_someone_who_left_still_decides_and_sees_only_what_is_cited(client, db, world, fake_llm):
    cite_all(fake_llm)
    w = world
    s = new(client, w)
    groups.remove_member(db, w.g.id, w.alan.id)
    db.commit()
    seen = get(client, w.alan, s["id"])
    assert seen["can"]["approve"] and not seen["can"]["edit"] and len(seen["timeline"]) <= len(s["timeline"])
    assert [x["id"] for x in client.get("/v1/makingof/stories", headers=auth(w.alan)).json()] == [s["id"]]
    assert client.put(f"/v1/makingof/stories/{s['id']}/claims", headers=auth(w.alan), json={"claims": []}).status_code == 403
    assert act(client, w.ada, s["id"], "approve").status_code == 200
    assert act(client, w.ada, s["id"], "publish").status_code == 409  # Alan has not approved


def test_decline_blocks_publishing_and_is_shown(client, world, fake_llm):
    cite_all(fake_llm)
    w = world
    s = new(client, w)
    act(client, w.ada, s["id"], "approve")
    act(client, w.alan, s["id"], "approve")
    out = act(client, w.alan, s["id"], "decline", note="Not my words").json()
    assert out["status"] == "draft" and w.alan.id not in out["approvals"]
    assert any(p["declined"] and p["note"] == "Not my words" for p in out["people"])
    assert act(client, w.ada, s["id"], "publish").status_code == 409


def test_publish_is_all_or_nothing(client, world, fake_llm, social, monkeypatch):
    cite_all(fake_llm)
    w = world
    s = new(client, w)
    long = " ".join(f"measurement{n}" for n in range(30))
    r = client.put(f"/v1/makingof/stories/{s['id']}/claims", headers=auth(w.ada),
                   json={"claims": [{"text": f"Line {i} {long}", "refs": all_refs(s)} for i in range(4)]})
    assert r.status_code == 200, r.text
    act(client, w.ada, s["id"], "approve")
    assert act(client, w.alan, s["id"], "approve").json()["status"] == "approved"
    real, calls = social.post_status, []

    def flaky(*a, **k):
        calls.append(1)
        if len(calls) > 1:
            raise RuntimeError("feed down")
        return real(*a, **k)

    monkeypatch.setattr(social, "post_status", flaky)
    before = len(social.statuses)
    r = act(client, w.ada, s["id"], "publish")
    assert r.status_code == 503 and len(social.statuses) == before
    assert get(client, w.ada, s["id"])["status"] == "approved"


def test_named_person_can_take_it_down(client, world, fake_llm, social):
    cite_all(fake_llm)
    w = world
    s = new(client, w)
    out = publish(client, w, s["id"])
    n = len(social.statuses)
    assert out["status"] == "published" and act(client, w.mere, s["id"], "unpublish").status_code == 403
    assert client.delete(f"/v1/makingof/stories/{s['id']}", headers=auth(w.ada)).status_code == 409
    assert act(client, w.alan, s["id"], "unpublish").json()["status"] == "retracted"
    assert len(social.statuses) == n - len(out["status_ids"])
    assert act(client, w.ada, s["id"], "reopen").json()["status"] == "draft"


def test_revoking_a_private_item_takes_down_a_published_story(client, db, world, fake_llm, social):
    from agora.modules.feed import deadends

    cite_all(fake_llm)
    w = world
    de = deadends.create(db, w.alan.id, "Dead calibration", "body", [], "private")
    db.commit()
    body = {"group_id": w.g.id, "item_kind": "deadend", "item_id": de.id}
    client.put("/v1/makingof/optins", headers=auth(w.alan), json=body)
    s = new(client, w)
    publish(client, w, s["id"])
    n = len(social.statuses)
    assert client.post("/v1/makingof/optins/revoke", headers=auth(w.alan), json=body).json() == {"removed": 1}
    out = get(client, w.ada, s["id"])
    assert out["status"] == "retracted" and len(social.statuses) < n
    assert "Dead calibration" not in json.dumps(out)


def test_private_and_reopen_and_delete(client, world, fake_llm):
    cite_all(fake_llm)
    w = world
    s = new(client, w)
    assert act(client, w.ada, s["id"], "keep-private").json()["status"] == "private"
    assert act(client, w.ada, s["id"], "approve").status_code == 409
    assert act(client, w.ada, s["id"], "reopen").json()["status"] == "draft"
    assert client.delete(f"/v1/makingof/stories/{s['id']}", headers=auth(w.mere)).status_code == 403
    assert client.delete(f"/v1/makingof/stories/{s['id']}", headers=auth(w.ada)).status_code == 200
    assert client.get(f"/v1/makingof/stories/{s['id']}", headers=auth(w.ada)).status_code == 404


@pytest.mark.parametrize("policy,optin,note", [("humans_only", True, "group_no_ai"), ("read", False, "no_opt_in")])
def test_no_ai_without_group_and_member_consent(client, db, world, fake_llm, policy, optin, note):
    from agora.modules.agents import runtime

    w = world
    w.g.ai_policy = policy
    runtime.get_settings_row(db, w.ada.id).ai_opt_in = optin
    db.commit()
    s = new(client, w)
    assert s["draft_source"] == "template" and s["ai_note"] == note and fake_llm.calls == []


def test_ai_failure_gives_a_plain_draft_and_says_so(client, world, fake_llm):
    def boom(system, messages):
        raise RuntimeError("provider down")

    fake_llm.responder = boom
    s = new(client, world)
    assert s["draft_source"] == "template" and s["ai_note"] == "ai_unavailable" and s["claims"]


def test_claims_with_unsupported_numbers_or_people_are_rejected():
    items = [{"ref": "T1", "id": "a", "at": "2026-03-04T00:00:00", "who": "Ada Lovett", "label": "idea"},
             {"ref": "T2", "id": "b", "at": "2026-05-06T00:00:00", "who": "Alan Turner", "label": "code"}]
    raw = json.dumps([{"text": "Ada Lovett had the idea in 2026.", "refs": ["T1"]},
                      {"text": "They got 97 percent accuracy.", "refs": ["T1"]},
                      {"text": "Alan Turner had the idea.", "refs": ["T1"]}])
    ok, bad = drafting.parse_claims(raw, items)
    assert [c["text"] for c in ok] == ["Ada Lovett had the idea in 2026."] and len(bad) == 2


def test_deletion_removes_the_person_and_export_includes_their_part(client, db, world, fake_llm, social):
    cite_all(fake_llm)
    w = world
    s = new(client, w)
    publish(client, w, s["id"])
    exported = api.export_user_data(db, w.alan.id)["stories"][0]
    assert exported["approved_by_me"] and any("pipeline" in i["label"] for i in exported["my_items"])
    events.publish(db, "user.deleted", {"user_id": w.alan.id})
    db.commit()
    row = db.get(MakingofStory, s["id"])
    db.refresh(row)
    assert row.status == "retracted" and w.alan.id not in json.dumps(
        [row.timeline, row.required_approvers, row.approvals])


def test_private_ip_records_of_the_drafter_stay_out(client, db, world, fake_llm):
    from agora.modules.ipregistry import api as ip
    from agora.modules.ledger import api as ledger

    cite_all(fake_llm)
    w = world
    ledger.log_contribution(db, w.g.id, "p1", w.ada.id, "data", "collected", hashes=["d" * 64])
    ip.register(db, w.ada.id, "dataset", "My secret side project", "d" * 64, "CC-BY-4.0", None, {"visibility": "private"})
    db.commit()
    assert "side project" not in json.dumps(new(client, w))


def test_daily_draft_limit_and_unknown_paper(client, world, fake_llm):
    cite_all(fake_llm)
    w = world
    r = client.post("/v1/makingof/stories", headers=auth(w.ada), json={"group_id": w.g.id, "manuscript_id": "nope"})
    assert r.status_code == 404
    codes = [client.post("/v1/makingof/stories", headers=auth(w.ada),
                         json={"group_id": w.g.id, "subject_id": "p1"}).status_code for _ in range(11)]
    assert codes[:10] == [201] * 10 and codes[10] == 409


def test_long_story_is_refused_rather_than_cut():
    assert len(service.chunks("\n".join("x" * 400 for _ in range(60)))) > service.MAX_POSTS
