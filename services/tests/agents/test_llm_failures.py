"""When the provider is slow, busy, down, declines or sends nothing, members get a plain sentence: never a 500, never silence."""
from __future__ import annotations

import pytest
from sqlalchemy import func, select

from agora.core import events, llm
from agora.core.llm_anthropic import LLMError
from agora.modules.agents import api as agents_api
from agora.modules.agents import failures, gateway
from agora.modules.agents import runtime as rt
from agora.modules.agents.models import AuditLog, BudgetCounter, Usage
from tests.agents.chat_helpers import post
from tests.agents.world import FailingLLM, agents_of, group, opt_in
from tests.conftest import auth

CASES = [(LLMError("SECRET", "refusal"), 422, "declined"), (LLMError("SECRET", "rate_limit", True), 503, "busy"),
         (LLMError("SECRET", "api", True), 503, "busy"), (LLMError("SECRET", "auth"), 503, "not available"),
         (LLMError("SECRET", "connection", True), 503, "reached"), (TimeoutError("SECRET"), 503, "too long"),
         (ValueError("SECRET"), 503, "not available")]


@pytest.mark.parametrize(("exc", "status", "words"), CASES)
def test_ask_route_answers_in_plain_words(client, db, make_user, exc, status, words):
    a = make_user("Ann")
    g = group(db, a, with_assistant=True)
    llm.set_llm(FailingLLM(exc))
    r = client.post(f"/v1/agents/groups/{g.id}/ask", json={"text": "hi"}, headers=auth(a))
    assert r.status_code == status and words in r.json()["detail"] and "SECRET" not in r.text


@pytest.mark.parametrize("exc", [c[0] for c in CASES])
def test_a_mention_in_chat_always_gets_a_visible_reply(db, make_user, chat, exc):
    a = make_user("Ann")
    g = group(db, a, with_assistant=True)
    llm.set_llm(FailingLLM(exc))
    events.publish(db, "chat.message", {"user_id": a.id, "group_id": g.id, "topic": "t", "text": "@ai hello?"})
    text = chat.called("send_channel_message")[-1][0][2]
    assert text.startswith(rt.AI_LABEL) and "can't help right now" in text and "SECRET" not in text


def test_a_bug_in_the_assistant_still_answers(db, make_user, chat, monkeypatch):
    from agora.modules.agents import assistant

    a = make_user("Ann")
    g = group(db, a, with_assistant=True)
    monkeypatch.setattr(assistant, "run_command", lambda *x, **k: 1 / 0)
    events.publish(db, "chat.message", {"user_id": a.id, "group_id": g.id, "topic": "t", "text": "@ai hello?"})
    assert failures.GENERIC_CHAT in chat.called("send_channel_message")[-1][0][2]


def test_operator_pause_in_chat_is_plain(db, make_user, chat, monkeypatch):
    a = make_user("Ann")
    g = group(db, a, with_assistant=True)
    monkeypatch.setattr(gateway, "agents_paused", lambda db: True)
    events.publish(db, "chat.message", {"user_id": a.id, "group_id": g.id, "topic": "t", "text": "@ai hello?"})
    text = chat.called("send_channel_message")[-1][0][2]
    assert "paused right now" in text and "operator" not in text


def test_empty_answer_is_an_error_and_is_charged(db, make_user):
    llm.set_llm(FailingLLM(result=llm.LLMResult(text="  ", input_tokens=10, output_tokens=5, model="claude-haiku-5-5")))
    with pytest.raises(failures.AIUnavailable) as e:
        agents_api.ask_llm(db, "u1", "t", "S", [{"role": "user", "content": "x"}])
    assert e.value.kind == "empty" and isinstance(e.value, failures.LLMError)
    assert db.scalar(select(func.count(Usage.id))) == 1
    assert db.scalar(select(func.sum(BudgetCounter.tokens)).where(BudgetCounter.period.like("d:%"), BudgetCounter.scope_type == "owner")) == 15
    row = db.scalars(select(AuditLog).where(AuditLog.action == "llm.failed")).one()
    assert row.detail["why"] == "empty"


def test_failure_gives_the_reservation_back(db):
    llm.set_llm(FailingLLM(LLMError("x", "refusal")))
    with pytest.raises(failures.AIUnavailable):
        agents_api.ask_llm(db, "u1", "t", "S", [{"role": "user", "content": "x"}])
    assert db.scalar(select(func.sum(BudgetCounter.tokens))) == 0 and db.scalar(select(func.count(Usage.id))) == 0


def test_brief_draft_and_chat_engine_down(client, db, make_user, chat, monkeypatch):
    a = make_user("Ann")
    g = group(db, a)
    agents_of(db, a)
    post(chat, g.zulip_channel_id, "t", a, "news")
    llm.set_llm(FailingLLM(LLMError("x", "rate_limit", True)))
    assert client.post("/v1/agents/personal/brief", json={}, headers=auth(a)).status_code == 503
    r = client.post("/v1/agents/personal/drafts", json={"kind": "post", "group_id": g.id, "instructions": "x"}, headers=auth(a))
    assert r.status_code == 503 and client.get("/v1/agents/approvals", headers=auth(a)).json() == []
    monkeypatch.setattr(chat, "get_messages", lambda *x, **k: 1 / 0)
    r = client.post("/v1/agents/personal/brief", json={}, headers=auth(a))
    assert r.status_code == 503 and "cannot be read" in r.json()["detail"]


def test_prescreen_and_room_store_the_reason(client, db, make_user):
    a, b = make_user("Ann"), make_user("Bob")
    group(db, a, b)
    ag = agents_of(db, a, b)
    llm.set_llm(FailingLLM(LLMError("SECRET", "api", True)))
    r = client.post("/v1/agents/prescreen", json={"other_user_id": b.id}, headers=auth(a)).json()
    assert r["status"] == "failed" and "busy" in r["error"] and r["report"] == {}
    assert client.get(f"/v1/agents/prescreen/{r['id']}", headers=auth(b)).status_code == 404  # nothing for Bob to see
    room = client.post("/v1/agents/rooms", json={"name": "R", "question": "Q?", "user_ids": [b.id]}, headers=auth(a)).json()
    gid = room["group_id"]
    client.post(f"/v1/agents/rooms/{gid}/accept", headers=auth(b))
    r = client.post(f"/v1/agents/rooms/{gid}/run", json={}, headers=auth(a)).json()
    assert r["status"] == "open" and "busy" in r["error"] and r["can_run"] is True and r["rounds_done"] == 0
    llm.set_llm(llm.FakeLLM(responses=["one", "two"]))
    r = client.post(f"/v1/agents/rooms/{gid}/run", json={}, headers=auth(a)).json()
    assert r["error"] is None and [t["text"] for t in r["turns"]] == ["one", "two"]
    assert {t["agent_id"] for t in r["turns"]} == {x.id for x in ag}


def test_answer_room_is_added_for_hosted_models_only():
    assert gateway.output_caps("standard", 400, hosted=False) == (400, 400)
    for tier in ("fast", "standard", "deep"):
        sent, billed = gateway.output_caps(tier, 400, hosted=True)
        assert 400 <= sent <= billed and billed >= 1400  # the budget reserves the most that can be billed


def test_a_refused_answer_is_charged_for_what_it_used(db):
    exc = LLMError("x", "refusal")
    exc.input_tokens, exc.output_tokens, exc.model = 100, 7, "claude-haiku-5-5"
    llm.set_llm(FailingLLM(exc))
    with pytest.raises(failures.AIUnavailable):
        agents_api.ask_llm(db, "u1", "t", "S", [{"role": "user", "content": "x"}])
    assert rt.usage_totals(db, "owner", "u1")["day"]["tokens"] == 107


def test_prices_follow_the_public_list():
    assert rt.estimate_cost("claude-sonnet-5-6", 1_000_000, 0) == 2.0 and rt.estimate_cost("claude-opus-5-6", 0, 1_000_000) == 20.0
    assert rt.estimate_cost("claude-haiku-5-5", 100_000, 0) == pytest.approx(0.01)
    assert rt.estimate_cost("claude-haiku-5-5-20261001", 200_000, 0) == pytest.approx(0.10)  # long prompts cost more
    assert rt.estimate_cost("somebody-elses-model", 1_000_000, 0) == rt.estimate_cost("standard", 1_000_000, 0)


def test_ask_from_opted_out_member_works_and_state_says_what_is_read(client, db, make_user, fake_llm):
    a, b = make_user("Ann"), make_user("Bob")
    g = group(db, a, b, with_assistant=True)
    opt_in(db, a)
    assert client.post(f"/v1/agents/groups/{g.id}/ask", json={"text": "hi"}, headers=auth(b)).status_code == 200
    assert client.get(f"/v1/agents/groups/{g.id}/assistant", headers=auth(b)).json()["my_ai_opt_in"] is False
