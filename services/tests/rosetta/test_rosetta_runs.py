"""What a run costs and what may interrupt it: the gateway's per-minute limit, outages, deletion and withdrawal."""
from __future__ import annotations

import json

import pytest

from agora.core import events
from agora.modules.rosetta import api, pipeline, search, service
from tests.conftest import auth
from tests.rosetta.test_rosetta_hardening import agree, script, work, world  # noqa: F401


def report(client, me):
    r = client.get("/v1/rosetta/report", headers=auth(me))
    assert r.status_code == 200, r.text
    return r.json()


def test_four_problems_fit_in_the_members_model_calls_per_minute(client, world, fake_llm):  # noqa: F811
    """One call per problem and step (nine for four problems) always hit the six-a-minute limit: no such report could
    ever be written."""
    me, fake = world
    names = ["one", "two", "three", "four"]
    fake.by_query = {f"query {n}": [work(f"W{i}")] for i, n in enumerate(names, 1)}

    def respond(system, messages):
        if "extract" in system:
            return json.dumps({"problems": [{"problem": f"problem {n}", "method": ""} for n in names]})
        if "rewrite" in system:
            return json.dumps({"rewrites": [{"n": i, "queries": [f"query {n}"]} for i, n in enumerate(names, 1)]})
        return json.dumps({"picks": [{"n": 4, "id": "W4"}, {"n": 2, "id": "W2"}, {"n": 1, "id": "W3"},  # not its paper
                                     {"n": 9, "id": "W1"}, {"n": 2, "id": "W1"}, {"n": 1, "id": "W1"}]})

    fake_llm.responder = respond
    agree(client, me)
    r = report(client, me)
    assert r["error"] is None and len(fake_llm.calls) == 3
    assert [(i["problem"], i["paper"]["id"]) for i in r["items"]] == [("problem one", "W1"), ("problem two", "W2"),
                                                                      ("problem four", "W4")]
    assert r["sent_queries"] == [f"query {n}" for n in names]
    r = client.post("/v1/rosetta/report/regenerate", headers=auth(me))  # and a second one in the same minute
    assert r.status_code == 200, r.text


def test_a_model_that_does_not_answer_is_not_a_missing_match(client, world, fake_llm):  # noqa: F811
    me, fake = world

    def down(system, messages):
        raise RuntimeError("provider down")

    fake_llm.responder = down
    agree(client, me)
    r = report(client, me)
    assert "The AI did not answer, so no new report was written" in r["error"] and r["state"] == "none" and r["runs_left"] == 3
    assert fake.calls == [], "nothing is sent out for a report that cannot be written"


def test_reading_does_not_retry_a_failed_run_every_time(client, db, world, fake_llm):  # noqa: F811
    me, _ = world
    script(fake_llm)

    class Down:
        def search(self, *a, **k):
            raise RuntimeError("boom")

    search.set_client(Down())
    agree(client, me)
    assert "did not answer" in report(client, me)["error"]
    calls = len(fake_llm.calls)
    sent = ["connectivity threshold in random graphs"]
    assert report(client, me)["sent_queries"] == sent and api.export_user_data(db, me.id)["sent_queries"] == sent
    for _ in range(3):
        r = report(client, me)
        assert r["error"] == service.LAST_FAILED and r["generating"] is False and r["runs_left"] == 3
    assert len(fake_llm.calls) == calls
    search.set_client(search.FakeSearch([work()]))
    assert client.post("/v1/rosetta/report/regenerate", headers=auth(me)).json()["items"], "the button still works"
    assert report(client, me)["error"] is None


@pytest.mark.parametrize("change", ["delete", "withdraw"])
def test_nothing_is_sent_or_saved_after_the_member_changed_their_mind(client, db, world, fake_llm, change):  # noqa: F811
    me, _ = world
    script(fake_llm, queries=("first query", "second query"))
    agree(client, me)

    class Meanwhile(search.FakeSearch):
        def search(self, *a, **k):
            if not self.calls:
                if change == "delete":
                    client.delete("/v1/rosetta/report", headers=auth(me))
                else:
                    client.put("/v1/rosetta/consent", headers=auth(me), json={"search": False})
            return super().search(*a, **k)

    slow = Meanwhile([work()])
    search.set_client(slow)
    r = client.post("/v1/rosetta/report/regenerate", headers=auth(me))
    assert r.status_code == 409 and [q for q, _ in slow.calls] == ["first query"]
    assert client.get("/v1/rosetta/report", headers=auth(me)).json()["items"] == []


def test_a_report_deleted_while_the_model_chooses_stays_deleted(client, world, fake_llm):  # noqa: F811
    me, _ = world
    script(fake_llm)
    normal = fake_llm.responder

    def respond(system, messages):
        if "extract" not in system and "rewrite" not in system:
            client.delete("/v1/rosetta/report", headers=auth(me))
        return normal(system, messages)

    fake_llm.responder = respond
    agree(client, me)
    assert client.post("/v1/rosetta/report/regenerate", headers=auth(me)).status_code == 409
    r = report(client, me)
    assert r["items"] == [] and r["state"] == "none"


def test_a_profile_changed_during_the_run_leaves_the_report_stale(client, db, world, fake_llm):  # noqa: F811
    me, _ = world
    script(fake_llm)
    normal = fake_llm.responder

    def respond(system, messages):
        if "extract" in system:
            client.patch("/v1/profile/me", headers=auth(me), json={"bio": "I now study tides"})
        return normal(system, messages)

    fake_llm.responder = respond
    agree(client, me)
    assert report(client, me)["stale"] is True
    events.publish(db, "profile.updated", {"user_id": me.id})


def test_a_member_in_the_field_is_found_behind_nearer_people_of_other_fields(client, db, world, make_user, monkeypatch):  # noqa: F811
    me, _ = world
    other, right = make_user("Nearer Person"), make_user("Pim Field")
    client.patch("/v1/profile/me", headers=auth(right), json={"fields": ["Statistical physics"], "visibility": {"fields": "public"}})
    from agora.modules.matching import api as mapi

    def fake_search(db_, text, **kw):
        assert kw["viewer_id"] == me.id
        return [{"user_id": (right if text == "Statistical physics" else other).id, "score": 1.0, "why": ""}]

    monkeypatch.setattr(mapi, "search_people", fake_search)
    assert pipeline.find_person(db, me.id, work())["member_id"] == right.id
