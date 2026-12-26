"""Consent, privacy of what leaves Agora, discovery and blocks on every read, run limits, failures and deletion."""
from __future__ import annotations

import json

import pytest

from agora.core import events
from agora.modules.rosetta import api, links, pipeline, search, service
from agora.modules.rosetta.models import RosettaConsent, RosettaReport
from tests.conftest import auth

PICK = [{"id": "W1", "your_term": "outbreak", "their_term": "percolation", "explanation": "Same threshold."}]


def work(wid="W1", field="Statistical physics", **kw):
    return {"id": wid, "doi": "https://doi.org/10.1234/abc", "title": "Percolation", "abstract": "a", "year": 2015,
            "field": field, "authors": [{"name": "Ada Phys", "orcid": "javascript:alert(1)",
                                          "openalex_id": "https://openalex.org/A1", "corresponding": True}], **kw}


@pytest.fixture
def world(db, client, make_user, monkeypatch):
    me = make_user("Rhea Quillfeather")
    from agora.modules.agents import runtime
    from agora.modules.profile import service as profiles

    runtime.get_settings_row(db, me.id).ai_opt_in = True
    db.commit()
    r = client.patch("/v1/profile/me", headers=auth(me), json={
        "bio": "I model outbreaks", "fields": ["Epidemiology"],
        "open_questions": ["Why do SECRETTOPIC clusters die out?"], "visibility": {"open_questions": "private"}})
    assert r.status_code == 200, r.text
    assert profiles.get_row(db, me.id) is not None
    fake = search.FakeSearch([work()])
    search.set_client(fake)
    yield me, fake
    search.set_client(None)


def script(fake_llm, picks=PICK, queries=("connectivity threshold in random graphs",)):
    def respond(system, messages):
        if "extract" in system:
            return json.dumps({"problems": [{"problem": "spread on networks", "method": "simulation"}]})
        if "rewrite" in system:
            return json.dumps({"rewrites": [{"n": 1, "queries": list(queries)}]})
        return json.dumps({"picks": picks})

    fake_llm.responder = respond


def agree(client, me):
    assert client.put("/v1/rosetta/consent", headers=auth(me), json={"search": True}).status_code == 200


def test_nothing_is_sent_without_the_search_consent(client, db, world, fake_llm):
    me, fake = world
    script(fake_llm)
    r = client.get("/v1/rosetta/report", headers=auth(me)).json()
    assert r["needs_search_consent"] is True and r["items"] == [] and "OpenAlex" in r["search_notice"]
    assert client.post("/v1/rosetta/report/regenerate", headers=auth(me)).status_code == 403
    assert api.blind_spot_report(db, me.id) is None
    events.publish(db, "profile.updated", {"user_id": me.id})
    assert fake.calls == [] and fake_llm.calls == []


def test_consent_can_be_withdrawn(client, db, world, fake_llm):
    me, _ = world
    script(fake_llm)
    agree(client, me)
    assert client.get("/v1/rosetta/report", headers=auth(me)).json()["items"]
    r = client.put("/v1/rosetta/consent", headers=auth(me), json={"search": False}).json()
    assert r["needs_search_consent"] is True
    assert client.post("/v1/rosetta/report/regenerate", headers=auth(me)).status_code == 403
    assert db.query(RosettaConsent).count() == 0


def test_private_fields_never_reach_model_or_search(client, world, fake_llm):
    me, fake = world
    fake_llm.responder = lambda s, m: "not json"  # forces the raw fallback to the search
    agree(client, me)
    client.get("/v1/rosetta/report", headers=auth(me))
    assert fake.calls, "the bio was searched instead"
    assert "SECRETTOPIC" not in json.dumps(fake.calls) + json.dumps([c["messages"] for c in fake_llm.calls])


def test_queries_are_scrubbed_and_shown(client, world, fake_llm):
    me, fake = world
    script(fake_llm, queries=("Rhea Quillfeather rq@uni.edu https://x.test/a 0000-0002-1825-0097 percolation",))
    agree(client, me)
    r = client.get("/v1/rosetta/report", headers=auth(me)).json()
    assert fake.calls[0][0] == "percolation" and r["sent_queries"] == ["percolation"]


def test_links_are_rebuilt_from_validated_ids(client, world, fake_llm):
    me, _ = world
    script(fake_llm)
    agree(client, me)
    item = client.get("/v1/rosetta/report", headers=auth(me)).json()["items"][0]
    assert item["paper"]["doi"] == "10.1234/abc" and item["paper"]["url"] == "https://doi.org/10.1234/abc"
    assert item["person"]["orcid_url"] is None and item["person"]["openalex_url"] == "https://openalex.org/A1"
    assert links.clean_doi("javascript:alert(1)") is None
    assert links.paper_url(None, "evil.example") is None


def test_member_suggestion_respects_field_blocks_and_discovery_on_every_read(client, db, world, fake_llm, make_user,
                                                                             monkeypatch):
    me, _ = world
    other = make_user("Pim Field")
    assert client.patch("/v1/profile/me", headers=auth(other),
                        json={"fields": ["Statistical physics"], "visibility": {"fields": "public"}}).status_code == 200
    from agora.modules.matching import api as mapi

    seen = {}

    def fake_search(db_, text, exclude_user_ids=(), limit=20, viewer_id=None, basis=None):
        seen["viewer"] = viewer_id
        return [{"user_id": other.id, "score": 1.0, "why": ""}]

    monkeypatch.setattr(mapi, "search_people", fake_search)
    script(fake_llm)
    agree(client, me)
    item = client.get("/v1/rosetta/report", headers=auth(me)).json()["items"][0]
    assert seen["viewer"] == me.id and item["person"] == {"kind": "member", "user_id": other.id,
                                                          "display_name": "Pim Field"}
    assert client.post(f"/v1/moderation/blocks/{me.id}", headers=auth(other)).status_code == 201
    item = client.get("/v1/rosetta/report", headers=auth(me)).json()["items"][0]
    assert item["person"]["kind"] == "author" and other.id not in json.dumps(item)
    assert other.id not in json.dumps(api.export_user_data(db, me.id))


def test_member_outside_the_field_is_not_presented(db, world, make_user, monkeypatch):
    me, _ = world
    other = make_user("Irrelevant")
    from agora.modules.matching import api as mapi

    monkeypatch.setattr(mapi, "search_people", lambda *a, **k: [{"user_id": other.id, "score": 1.0, "why": ""}])
    assert pipeline.find_person(db, me.id, work())["member_id"] is None


def test_deleted_member_leaves_other_reports(client, db, world, fake_llm, make_user):
    me, _ = world
    script(fake_llm)
    agree(client, me)
    client.get("/v1/rosetta/report", headers=auth(me))
    row = service.get_row(db, me.id)
    db.refresh(row)
    row.items = [{**row.items[0], "member_id": "gone"}]
    db.commit()
    api.delete_user_data(db, "gone")
    db.commit()
    assert service.get_row(db, me.id).items[0]["member_id"] is None


def test_search_down_keeps_the_report_and_does_not_count_the_run(client, db, world, fake_llm):
    me, _ = world
    script(fake_llm)
    agree(client, me)
    first = client.get("/v1/rosetta/report", headers=auth(me)).json()
    assert first["runs_left"] == 2

    class Down:
        def search(self, *a, **k):
            raise RuntimeError("boom")

    search.set_client(Down())
    r = client.post("/v1/rosetta/report/regenerate", headers=auth(me))
    assert r.status_code == 503
    after = client.get("/v1/rosetta/report", headers=auth(me)).json()
    assert after["items"] == first["items"] and after["runs_left"] == 2 and after["generating"] is False


def test_unconfigured_search_is_said_not_faked(client, world, fake_llm):
    me, _ = world
    offline = search.FakeSearch()
    offline.offline = True
    search.set_client(offline)
    agree(client, me)
    r = client.get("/v1/rosetta/report", headers=auth(me)).json()
    assert r["search_available"] is False and r["state"] == "none"
    assert client.post("/v1/rosetta/report/regenerate", headers=auth(me)).status_code == 503


def test_one_run_at_a_time(client, db, world, fake_llm):
    me, _ = world
    script(fake_llm)
    agree(client, me)
    client.get("/v1/rosetta/report", headers=auth(me))
    row = service.get_row(db, me.id)
    db.refresh(row)
    row.generating_at = service.utcnow()
    db.commit()
    assert client.post("/v1/rosetta/report/regenerate", headers=auth(me)).status_code == 409


def test_stale_read_never_fails_when_the_daily_limit_is_used(client, db, world, fake_llm):
    me, _ = world
    script(fake_llm)
    agree(client, me)
    client.get("/v1/rosetta/report", headers=auth(me))
    row = service.get_row(db, me.id)
    db.refresh(row)
    row.stale, row.runs = True, [service.utcnow().isoformat()] * 3
    row.generated_at = service.utcnow() - service.timedelta(hours=10)
    db.commit()
    r = client.get("/v1/rosetta/report", headers=auth(me))
    assert r.status_code == 200 and r.json()["stale"] is True and r.json()["items"]


def test_empty_profile_and_no_matches_are_different(client, db, make_user, fake_llm):
    from agora.modules.agents import runtime

    u = make_user("Empty")
    runtime.get_settings_row(db, u.id).ai_opt_in = True
    db.commit()
    search.set_client(search.FakeSearch([work()]))
    try:
        agree(client, u)
        r = client.post("/v1/rosetta/report/regenerate", headers=auth(u))
        assert r.status_code == 422 and "profile" in r.json()["detail"]
        client.patch("/v1/profile/me", headers=auth(u), json={"bio": "I study tides"})
        script(fake_llm, picks=[])
        assert client.post("/v1/rosetta/report/regenerate", headers=auth(u)).json()["state"] == "no_matches"
    finally:
        search.set_client(None)


def test_feedback_is_shown_report_can_be_deleted_agents_refused(client, db, world, fake_llm, make_user):
    me, _ = world
    script(fake_llm)
    agree(client, me)
    key = client.get("/v1/rosetta/report", headers=auth(me)).json()["items"][0]["key"]
    for verdict in ("useful", "wrong"):
        client.post("/v1/rosetta/feedback", headers=auth(me), json={"item_key": key, "verdict": verdict})
    assert client.get("/v1/rosetta/report", headers=auth(me)).json()["items"][0]["feedback"] == "wrong"
    bot = make_user("Bot", is_agent=True)
    for method, path in (("GET", "/v1/rosetta/report"), ("POST", "/v1/rosetta/feedback")):
        assert client.request(method, path, headers=auth(bot), json={"item_key": key, "verdict": "useful"}).status_code == 403
    r = client.delete("/v1/rosetta/report", headers=auth(me)).json()
    assert r["items"] == [] and r["state"] == "none" and r["runs_left"] == 2
    events.publish(db, "user.deleted", {"user_id": me.id})
    db.commit()
    assert db.query(RosettaReport).count() == 0 and db.query(RosettaConsent).count() == 0


def test_openalex_identifies_the_operator_only_with_a_real_address(monkeypatch):
    monkeypatch.delenv("AGORA_INTEGRATIONS_CONTACT_EMAIL", raising=False)
    assert "mailto" not in search.user_agent()
    monkeypatch.setenv("AGORA_INTEGRATIONS_CONTACT_EMAIL", "ops@agora.invalid")
    assert "mailto" not in search.user_agent()
