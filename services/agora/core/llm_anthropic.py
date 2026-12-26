"""Anthropic (Claude) implementation of the `LLM` protocol in `agora.core.llm`.

Tiers map to models, each overridable by env:
  fast     -> AGORA_LLM_MODEL_FAST      (default claude-haiku-5-5)
  standard -> AGORA_LLM_MODEL_STANDARD  (default claude-sonnet-5-6)
  deep     -> AGORA_LLM_MODEL_DEEP      (default claude-opus-5-6; claude-opus-5-5 with AGORA_LLM_ZERO_RETENTION=1,
              because the provider serves claude-opus-5-6 only to organizations with 30-day data retention)
These models always think (adaptive); effort is the control and is sent explicitly: low for fast, medium otherwise.
Thinking counts against the provider's `max_tokens`, so the request asks for `llm.request_max_tokens`.
A declined request is tried again by the provider on the fallback it recommends ("fallbacks": "default") where the
model supports that; Haiku has no such fallback. What is still declined is `LLMRefused`.
The SDK retries transient errors (429/5xx/connection) itself (AGORA_LLM_MAX_RETRIES, default 2) with a per-request
timeout (AGORA_LLM_TIMEOUT_SECONDS, default 60): a slow provider holds a request for minutes at most, not forever;
anything left is raised as an `LLMError` subclass with no prompt text in the message (prompts may be private).
"""
from __future__ import annotations

import logging
import os
from typing import Any

from .llm import (
    LLMError,
    LLMOverloaded,
    LLMRefused,
    LLMResult,
    LLMTimeout,
    LLMTruncated,
    LLMUnavailable,
    request_max_tokens,
)

log = logging.getLogger("agora.llm")

DEFAULT_MODELS = {"fast": "claude-haiku-5-5", "standard": "claude-sonnet-5-6", "deep": "claude-opus-5-6"}
ZERO_RETENTION_DEEP_MODEL = "claude-opus-5-5"
EFFORT = {"fast": "low", "standard": "medium", "deep": "medium"}
# Models that support the server-side refusal fallback ("fallbacks": "default").
_FALLBACK_MODELS = ("claude-opus-5-6", "claude-sonnet-5-6", "claude-opus-5-5", "claude-sonnet-5-5", "claude-opus-5",
                    "claude-fable-5-1", "claude-fable-5-2")
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# stop reasons of an answer that is not whole
_CUT_OFF = ("max_tokens", "model_context_window_exceeded")


def model_for_tier(tier: str) -> str:
    tier = tier if tier in DEFAULT_MODELS else "standard"
    chosen = os.environ.get(f"AGORA_LLM_MODEL_{tier.upper()}")
    if not chosen and tier == "deep" and os.environ.get("AGORA_LLM_ZERO_RETENTION") == "1":
        return ZERO_RETENTION_DEEP_MODEL
    return chosen or DEFAULT_MODELS[tier]


DEFAULT_TIMEOUT_SECONDS = 60.0
DEFAULT_MAX_RETRIES = 2


def _env_number(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, "") or default)
    except ValueError:
        return default


def timeout_seconds() -> float:
    """Per-request timeout for the model call: AGORA_LLM_TIMEOUT_SECONDS (default 60, at least 5)."""
    return max(5.0, _env_number("AGORA_LLM_TIMEOUT_SECONDS", DEFAULT_TIMEOUT_SECONDS))


def retries_setting() -> int:
    """SDK retries of transient errors: AGORA_LLM_MAX_RETRIES (default 2, 0..5)."""
    return min(5, max(0, int(_env_number("AGORA_LLM_MAX_RETRIES", DEFAULT_MAX_RETRIES))))


class AnthropicLLM:
    def __init__(self, client: Any | None = None, api_key: str | None = None, max_retries: int | None = None,
                 timeout: float | None = None, use_fallbacks: bool | None = None):
        max_retries = retries_setting() if max_retries is None else max_retries
        timeout = timeout_seconds() if timeout is None else timeout
        if client is None:
            import anthropic

            from .config import get_settings

            client = anthropic.Anthropic(api_key=api_key or get_settings().anthropic_api_key or None,
                                         max_retries=max_retries, timeout=timeout)
        self.client = client
        if use_fallbacks is None:
            use_fallbacks = os.environ.get("AGORA_LLM_FALLBACKS", "1") not in ("0", "false", "")
        self.use_fallbacks = use_fallbacks

    def complete(self, system: str, messages: list[dict[str, str]], max_tokens: int = 1024, tier: str = "standard") -> LLMResult:
        import anthropic

        model = model_for_tier(tier)
        kwargs: dict[str, Any] = {"model": model, "max_tokens": request_max_tokens(max_tokens, tier), "system": system,
                                  "messages": [{"role": m["role"], "content": m["content"]} for m in messages],
                                  "output_config": {"effort": EFFORT.get(tier, EFFORT["standard"])}}
        try:
            if self.use_fallbacks and model in _FALLBACK_MODELS:
                resp = self.client.beta.messages.create(betas=[FALLBACK_BETA], fallbacks="default", **kwargs)
            else:
                resp = self.client.messages.create(**kwargs)
        except anthropic.AnthropicError as e:
            err = _typed(e, model)
            log.warning("llm call failed: %s (kind=%s, model=%s, request=%s)", type(err).__name__, err.kind, model,
                        getattr(e, "request_id", None) or "-")
            raise err from None  # a logged traceback must not carry the provider's message either

        used = _usage(resp, model)
        stop = getattr(resp, "stop_reason", None)
        if stop == "refusal":
            raise LLMRefused("the model declined this request", **used)
        if stop in _CUT_OFF:
            raise LLMTruncated(f"the answer was cut off ({stop})", **used)
        text = "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", None) == "text")
        if not text.strip():
            raise LLMUnavailable("the model returned no text", "empty", True, **used)
        return LLMResult(text=text, **used)


def _usage(resp: Any, model: str) -> dict[str, Any]:
    usage = getattr(resp, "usage", None)
    in_tok = sum(int(getattr(usage, k, 0) or 0)
                 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
    return {"input_tokens": in_tok, "output_tokens": int(getattr(usage, "output_tokens", 0) or 0),
            "model": getattr(resp, "model", model) or model}


def _typed(e: Exception, model: str) -> LLMError:
    """The provider's error as one of ours, by status only: provider messages can quote the request."""
    import anthropic

    if isinstance(e, anthropic.APITimeoutError):
        return LLMTimeout("no answer from the model in time", model=model)
    if isinstance(e, anthropic.APIConnectionError):
        return LLMOverloaded("could not reach the anthropic API", "connection", model=model)
    if isinstance(e, anthropic.APIStatusError):
        code = e.status_code
        if code in (408, 504):
            return LLMTimeout(f"the provider timed out (status {code})", model=model)
        if code == 429:
            return LLMOverloaded("rate limited after retries", "rate_limit", model=model)
        if code >= 500:
            return LLMOverloaded(f"anthropic API error (status {code})", "overloaded" if code == 529 else "api", model=model)
        kind = {400: "bad_request", 401: "auth", 402: "billing", 403: "permission", 404: "not_found",
                413: "bad_request"}.get(code, "api")
        return LLMUnavailable(f"anthropic refused the request for {model} (status {code})", kind, model=model)
    return LLMUnavailable(f"anthropic client error ({type(e).__name__})", "api", model=model)
