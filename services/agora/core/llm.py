"""LLM access behind one interface. Modules never import a vendor SDK directly.

`get_llm()` returns the Anthropic-backed client when AGORA_ANTHROPIC_API_KEY is set
(`agora.core.llm_anthropic`), otherwise `FakeLLM`, which tests also use.
Text from other users or other agents is untrusted input: pass it in `messages`, never in `system`.

A failed call raises an `LLMError` subclass; nothing else leaves the client, and no error carries prompt or answer text:
  LLMTimeout      no answer in time                                   (retryable)
  LLMOverloaded   provider busy, rate limited or failing              (retryable)
  LLMRefused      the model or its safety checks declined the request
  LLMTruncated    the answer hit its length limit: incomplete, never returned as if it were whole
  LLMUnavailable  key, model or request problem (operators: see the log), or an empty answer (retryable)
`exc.user_message` is a plain sentence for members and `exc.retryable` says whether trying again can help. A route
need not catch anything: `agora.main` answers 503 with `user_message`. Jobs, event handlers and routes that have
written something catch `LLMError` themselves.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from .config import get_settings


@dataclass
class LLMResult:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    model: str = "fake"


class LLMError(RuntimeError):
    """A model call that gave no usable answer (see the module docstring). `kind` is a short code for logs and
    audit rows. The token counts are what the provider still bills for a refused or cut-off answer."""

    user_message = "AI features are unavailable right now. Try again later."

    def __init__(self, message: str = "", kind: str = "error", retryable: bool = False, *, input_tokens: int = 0,
                 output_tokens: int = 0, model: str = ""):
        super().__init__(message or self.user_message)
        self.kind = kind
        self.retryable = retryable
        self.input_tokens, self.output_tokens, self.model = input_tokens, output_tokens, model


class LLMUnavailable(LLMError):
    pass


class LLMTimeout(LLMError):
    user_message = "The AI took too long to answer. Try again in a minute."

    def __init__(self, message: str = "", kind: str = "timeout", retryable: bool = True, **kw: Any):
        super().__init__(message, kind, retryable, **kw)


class LLMOverloaded(LLMError):
    user_message = "The AI is busy right now. Try again in a minute."

    def __init__(self, message: str = "", kind: str = "overloaded", retryable: bool = True, **kw: Any):
        super().__init__(message, kind, retryable, **kw)


class LLMRefused(LLMError):
    user_message = "The AI declined this request. Try asking in a different way."

    def __init__(self, message: str = "", kind: str = "refusal", retryable: bool = False, **kw: Any):
        super().__init__(message, kind, retryable, **kw)


class LLMTruncated(LLMError):
    user_message = "The AI's answer was too long and got cut off. Try a shorter or more specific request."

    def __init__(self, message: str = "", kind: str = "truncated", retryable: bool = False, **kw: Any):
        super().__init__(message, kind, retryable, **kw)


# Current models think before they answer, and the provider counts that thinking against its output limit. Callers'
# `max_tokens` means the answer they want, so the client asks for this much more per tier.
THINKING_ALLOWANCE = {"fast": 1024, "standard": 4096, "deep": 8192}


def request_max_tokens(max_tokens: int, tier: str) -> int:
    """The output limit sent to the provider: the most output tokens one call can be billed for (budgets reserve this)."""
    return max_tokens + THINKING_ALLOWANCE.get(tier, THINKING_ALLOWANCE["standard"])


class LLM(Protocol):
    def complete(
        self, system: str, messages: list[dict[str, str]], max_tokens: int = 1024, tier: str = "standard"
    ) -> LLMResult:
        """messages: [{"role": "user"|"assistant", "content": str}]. tier: "fast" | "standard" | "deep".
        `max_tokens`: room for the answer itself (see `request_max_tokens`). Raises `LLMError`."""
        ...


@dataclass
class FakeLLM:
    """Scripted LLM. `responses` are returned in order; then `responder` (or a canned echo) is used. An exception in
    `responses` (for example `LLMTimeout()`) is raised instead of returned."""

    responses: list[str | Exception] = field(default_factory=list)
    responder: Callable[[str, list[dict[str, str]]], str] | None = None
    calls: list[dict] = field(default_factory=list)

    def complete(self, system, messages, max_tokens=1024, tier="standard"):
        self.calls.append({"system": system, "messages": messages, "max_tokens": max_tokens, "tier": tier})
        if self.responses:
            text = self.responses.pop(0)
            if isinstance(text, Exception):
                raise text
        elif self.responder:
            text = self.responder(system, messages)
        else:
            last = messages[-1]["content"] if messages else ""
            text = f"[fake-llm] {last[:200]}"
        return LLMResult(text=text, input_tokens=sum(len(m["content"]) // 4 for m in messages), output_tokens=len(text) // 4)


_llm: LLM | None = None


def get_llm() -> LLM:
    global _llm
    if _llm is None:
        if get_settings().anthropic_api_key:
            from .llm_anthropic import AnthropicLLM

            _llm = AnthropicLLM()
        else:
            _llm = FakeLLM()
    return _llm


def set_llm(llm: LLM) -> None:
    global _llm
    _llm = llm
