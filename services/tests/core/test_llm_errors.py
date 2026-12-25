"""Provider failures become typed errors (agora.core.llm) that name no private text, and a route that does not handle
one answers 503 with a plain sentence."""
from __future__ import annotations

from types import SimpleNamespace

import anthropic
import httpx
import pytest

from agora.core import llm
from agora.core.llm_anthropic import AnthropicLLM, model_for_tier
from tests.conftest import auth

REQ = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
ASK = [{"role": "user", "content": "secret idea"}]


def _client(resp=None, exc=None):
    calls: list[dict] = []

    def create(**kw):
        calls.append(kw)
        if exc:
            raise exc
        return resp

    m = SimpleNamespace(create=create)
    return SimpleNamespace(messages=m, beta=SimpleNamespace(messages=m)), calls


def _resp(stop: str, *blocks):
    return SimpleNamespace(content=list(blocks), stop_reason=stop, model="m-x",
                           usage=SimpleNamespace(input_tokens=7, output_tokens=3))


def _status(code: int):
    r = httpx.Response(code, request=REQ, json={"error": {"message": "you sent: secret idea"}})
    return anthropic.APIStatusError("you sent: secret idea", response=r, body=None)


TEXT = SimpleNamespace(type="text", text="part of an ans")
THINKING = SimpleNamespace(type="thinking", thinking="")


@pytest.mark.parametrize("exc,cls,kind,retryable", [
    (anthropic.APITimeoutError(request=REQ), llm.LLMTimeout, "timeout", True),
    (anthropic.APIConnectionError(request=REQ), llm.LLMOverloaded, "connection", True),
    (_status(504), llm.LLMTimeout, "timeout", True),
    (_status(429), llm.LLMOverloaded, "rate_limit", True),
    (_status(529), llm.LLMOverloaded, "overloaded", True),
    (_status(500), llm.LLMOverloaded, "api", True),
    (_status(400), llm.LLMUnavailable, "bad_request", False),
    (_status(401), llm.LLMUnavailable, "auth", False),
    (_status(404), llm.LLMUnavailable, "not_found", False),
    (anthropic.AnthropicError("secret idea"), llm.LLMUnavailable, "api", False),
])
def test_provider_errors_are_typed_and_quote_nothing(exc, cls, kind, retryable):
    client, _ = _client(exc=exc)
    with pytest.raises(llm.LLMError) as e:
        AnthropicLLM(client=client).complete("s", ASK)
    assert type(e.value) is cls and (e.value.kind, e.value.retryable) == (kind, retryable)
    assert "secret" not in str(e.value) + e.value.user_message


@pytest.mark.parametrize("resp,cls,kind", [
    (_resp("refusal"), llm.LLMRefused, "refusal"),
    (_resp("max_tokens", THINKING, TEXT), llm.LLMTruncated, "truncated"),
    (_resp("model_context_window_exceeded", TEXT), llm.LLMTruncated, "truncated"),
    (_resp("end_turn", THINKING), llm.LLMUnavailable, "empty"),
])
def test_an_answer_that_is_not_whole_is_never_returned(resp, cls, kind):
    client, _ = _client(resp)
    with pytest.raises(llm.LLMError) as e:
        AnthropicLLM(client=client).complete("s", ASK)
    assert type(e.value) is cls and e.value.kind == kind
    assert (e.value.input_tokens, e.value.output_tokens, e.value.model) == (7, 3, "m-x")  # still billed
    assert "part of" not in str(e.value)


@pytest.mark.parametrize("tier,model,effort", [("fast", "claude-haiku-5-5", "low"),
                                               ("standard", "claude-sonnet-5-6", "medium"),
                                               ("deep", "claude-opus-5-6", "medium")])
def test_the_request_leaves_room_for_thinking_and_sets_effort(tier, model, effort):
    client, calls = _client(_resp("end_turn", THINKING, TEXT))
    out = AnthropicLLM(client=client).complete("s", ASK, max_tokens=200, tier=tier)
    kw = calls[0]
    assert out.text == "part of an ans" and kw["model"] == model and kw["output_config"] == {"effort": effort}
    assert kw["max_tokens"] == llm.request_max_tokens(200, tier) >= 1200
    assert not {"thinking", "temperature", "top_p", "top_k", "tool_choice"} & set(kw)
    assert ("fallbacks" in kw) is (tier != "fast")  # Haiku has no server-side fallback


def test_zero_retention_keeps_the_deep_tier_on_a_model_that_allows_it(monkeypatch):
    monkeypatch.setenv("AGORA_LLM_ZERO_RETENTION", "1")
    assert model_for_tier("deep") == "claude-opus-5-5" and model_for_tier("standard") == "claude-sonnet-5-6"
    monkeypatch.setenv("AGORA_LLM_MODEL_DEEP", "claude-opus-5-6")
    assert model_for_tier("deep") == "claude-opus-5-6"


@pytest.mark.parametrize("exc", [llm.LLMTimeout(), llm.LLMOverloaded(), llm.LLMRefused(), llm.LLMTruncated(),
                                 llm.LLMUnavailable("internal detail")])
def test_an_unhandled_llm_error_is_a_plain_503(exc, client, make_user, fake_llm):
    u = make_user("Ann", age_checked=True)

    def boom():
        llm.get_llm().complete("s", ASK)

    client.app.add_api_route("/v1/profile/llm-error-test", boom)
    routes = client.app.router.routes
    routes.insert(0, routes.pop())  # before /v1/profile/{user_id}
    try:
        fake_llm.responses = [exc]
        r = client.get("/v1/profile/llm-error-test", headers=auth(u))
    finally:
        routes.pop(0)
    assert r.status_code == 503 and r.json() == {"detail": exc.user_message}
    assert ("retry-after" in r.headers) is exc.retryable


def test_the_fake_llm_raises_scripted_errors_then_goes_on():
    f = llm.FakeLLM(responses=[llm.LLMTimeout(), "ok"])
    with pytest.raises(llm.LLMTimeout):
        f.complete("s", ASK)
    assert f.complete("s", ASK).text == "ok" and len(f.calls) == 2
