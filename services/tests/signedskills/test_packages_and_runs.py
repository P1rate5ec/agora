"""Tests that mean something, and running them."""
from __future__ import annotations

import time

import pytest

from agora.core.errors import BadRequest
from agora.modules.signedskills import packages, regexbox, runner
from tests.conftest import auth
from tests.signedskills.helpers import PKG, URL, draft, install, publish, register, sign_and_test


def _pkg(*tests, **k):
    return {**PKG, "tests": list(tests), **k}


def _t(expect, **k):
    return {"name": "t", "input": "q", "expect": expect, **k}


@pytest.mark.parametrize("tests", [
    [], [{"input": "x"}], [_t({})], [_t({"contains": []})], [_t({"contains": ["", "  "]})], [_t({"contians": ["x"]})],
    [_t({"regex": ".*"})], [_t({"regex": "("})], [_t({"regex": "a" * 201})], [_t({"max_chars": 0})], [_t({"max_chars": True})],
    [_t({"contains": "cite"})], [_t({"not_contains": ["x"]})], [_t({"max_chars": 100})], [_t({"contains": ["x"], "not_contains": ["X"]})],
    [_t({"contains": ["x"]}), _t({"contains": ["x"]})], [_t({"contains": ["x"]}, input=" ")]])
def test_tests_that_check_nothing_are_refused(tests):
    with pytest.raises(BadRequest):
        packages.validate(_pkg(*tests))


def test_a_package_has_one_form():
    c = packages.validate(_pkg(_t({"contains": [" cite "], "regex": "", "max_chars": None}), name="  Lit \n review "))
    assert c["name"] == "Lit review" and c["tests"][0]["expect"] == {"contains": ["cite"]}
    for tools in ([{"x": 1.5}], [{"x": 2**60}], ["x"], [{"x": "a\x00b"}]):
        with pytest.raises(BadRequest):
            packages.validate(_pkg(_t({"contains": ["x"]}), tools=tools))
    with pytest.raises(BadRequest):
        packages.validate(_pkg(_t({"contains": ["x"]}), instructions="a\x00b"))


def test_a_pattern_that_never_ends_is_cut_off(monkeypatch):
    monkeypatch.setattr(regexbox, "TIMEOUT_SECONDS", 0.5)
    started = time.monotonic()
    assert regexbox.search(r"(a+)+$", "a" * 60 + "b") == "slow"
    assert time.monotonic() - started < 5
    ok, fails = runner.check("a" * 60 + "b", {"regex": r"(a+)+$"})
    assert not ok and "too long" in fails[0]
    assert regexbox.search(r"\d{4}", "in 2024") == "match" and regexbox.search("x", "y") == "none"


def test_a_long_run_goes_on_where_it_stopped(world, monkeypatch):
    author, _, _, client = world
    s = register(client, author)
    v = draft(client, author, _pkg(*[_t({"contains": ["cite"]}, name=f"t{i}") for i in range(3)]))
    client.post(f"{URL}/versions/{v['version_id']}/sign", json={"signature": s.sign(v)}, headers=auth(author))
    monkeypatch.setattr(runner, "BUDGET_SECONDS", -1)
    seen = [client.post(f"{URL}/versions/{v['version_id']}/test", headers=auth(author)).json() for _ in range(3)]
    assert [(x["tests"]["passed"], x["tests"]["complete"], x["status"]) for x in seen] == [
        (1, False, "draft"), (2, False, "draft"), (3, True, "published")]
    assert runner.get_runner().calls == ["t0", "t1", "t2"]  # type: ignore[attr-defined]


def test_checking_again_never_changes_what_was_published(world, db):
    author, _, rando, client = world
    _, v = publish(client, author)
    install(client, rando, v["version_id"], "agent", rando.id)
    runner.set_runner(runner.FakeSkillRunner({"t1": "nothing useful"}))
    r = client.post(f"{URL}/versions/{v['version_id']}/test", headers=auth(author)).json()
    assert r["recheck_results"]["passed"] == 0 and r["test_results"]["passed"] == 1 and r["verification"]["ok"]
    from agora.modules.signedskills import api
    assert len(api.installed_skills(db, "agent", rando.id)) == 1


def test_editing_a_draft_starts_over(world):
    author, endorser, _, client = world
    s = register(client, author)
    v = draft(client, author)
    url = f"{URL}/versions/{v['version_id']}"
    client.post(f"{url}/sign", json={"signature": s.sign(v)}, headers=auth(author))
    e = client.put(url, json={**PKG, "name": "Better", "instructions": "Cite two."}, headers=auth(author)).json()
    assert e["name"] == "Better" and e["signers"] == [] and e["version"] == 1 and [b["code"] for b in e["blockers"]] == ["tests", "sign"]
    assert client.post(f"{url}/publish", headers=auth(author)).status_code == 409
    assert client.put(url, json=PKG, headers=auth(endorser)).status_code == 404
    assert sign_and_test(client, author, s, e)["status"] == "published"
    assert client.put(url, json=PKG, headers=auth(author)).status_code == 409
    assert client.delete(url, headers=auth(author)).status_code == 409
    d = draft(client, author, PKG, v["skill_id"])
    assert client.delete(f"{URL}/versions/{d['version_id']}", headers=auth(author)).status_code == 204
    assert [x["version"] for x in client.get(f"{URL}/skills/mine", headers=auth(author)).json()] == [1]


# ---- the real runner -----------------------------------------------------------------------------------------------
def _real(monkeypatch, fn):
    from agora.modules.agents import api as agents_api

    runner.set_runner(None)
    monkeypatch.setattr(agents_api, "ask_llm", fn)


def test_without_assistants_the_author_is_told_and_nothing_is_recorded(world, monkeypatch):
    from agora.core.release_gate import FeatureUnavailable

    def off(*a, **k):
        raise FeatureUnavailable("agents")

    author, _, _, client = world
    v = draft(client, author)
    _real(monkeypatch, off)
    r = client.post(f"{URL}/versions/{v['version_id']}/test", headers=auth(author))
    assert r.status_code == 503 and r.json()["detail"]["code"] == "ai_off" and "not switched on" in r.json()["detail"]["message"]
    got = client.get(f"{URL}/versions/{v['version_id']}", headers=auth(author)).json()
    assert got["test_results"] is None and got["tests"]["runs"] == 0


def test_an_unpublished_text_goes_out_only_with_consent(world, monkeypatch):
    from fastapi import HTTPException

    def policy(*a, confidential=False, **k):
        if confidential:
            raise HTTPException(503, "AI provider policy: confidential material needs a provider confirmed as zero-retention")
        return "I cite this."

    author, _, _, client = world
    v = draft(client, author)
    _real(monkeypatch, policy)
    url = f"{URL}/versions/{v['version_id']}/test"
    r = client.post(url, headers=auth(author))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ai_consent_needed"
    assert client.post(url, json={"consent": True}, headers=auth(author)).json()["tests"]["passed"] == 1


def test_skill_text_stays_out_of_the_system_prompt(world, db, monkeypatch):
    seen = {}

    def ask(db_, owner, purpose, system, messages, **k):
        seen.update(system=system, messages=messages)
        return "cite"

    author, _, _, client = world
    v = draft(client, author)
    _real(monkeypatch, ask)
    client.post(f"{URL}/versions/{v['version_id']}/test", headers=auth(author))
    assert PKG["instructions"] in seen["messages"][0]["content"] and PKG["instructions"] not in seen["system"]
