"""What a member is told when the AI cannot answer. One place turns provider trouble into a plain sentence.

`AIUnavailable` is both an HTTPException (a route answers 503, or 422 when the model declined) and the core
`LLMError` (callers that already handle a failed model call keep working). Details never carry prompt text.
"""
from __future__ import annotations

import asyncio

from fastapi import HTTPException

from agora.core import llm as core_llm
from agora.core.llm_anthropic import LLMError as _ProviderError

# The typed error lives in agora.core.llm once that module has it; until then the provider client's own class.
LLMError: type[RuntimeError] = getattr(core_llm, "LLMError", _ProviderError)

MESSAGES = {
    "timeout": "The AI took too long to answer. Please try again in a minute.",
    "overloaded": "The AI is very busy right now. Please try again in a few minutes.",
    "rate_limit": "The AI is very busy right now. Please try again in a few minutes.",
    "connection": "The AI cannot be reached right now. Please try again in a few minutes.",
    "refusal": "The AI declined to answer this. Try asking in a different way.",
    "too_long": "This is too much text for the AI to read at once. Try a shorter request or a single topic.",
    "truncated": "The AI ran out of room before it could finish. Try a smaller request.",
    "chat": "The group's messages cannot be read right now. Please try again in a few minutes.",
    "empty": "The AI sent back an empty answer. Please try again.",
}
DEFAULT_MESSAGE = "The AI is not available right now. Please try again later."
GENERIC_CHAT = "Something went wrong and I could not answer. Please try again in a minute."


class AIUnavailable(HTTPException, LLMError):  # type: ignore[misc, valid-type]
    """The model gave no usable answer. `kind` is a key of MESSAGES (or "error"); `detail` is safe to show."""

    def __init__(self, kind: str = "error", retryable: bool = False, *, input_tokens: int = 0, output_tokens: int = 0,
                 model: str = ""):
        self.kind, self.retryable = kind, retryable
        self.input_tokens, self.output_tokens, self.model = input_tokens, output_tokens, model
        HTTPException.__init__(self, status_code=422 if kind == "refusal" else 503, detail=MESSAGES.get(kind, DEFAULT_MESSAGE))
        self.user_message = self.detail


def kind_of(exc: BaseException) -> str:
    """A MESSAGES key for a failed model call. Reads the core error's `kind`; falls back to the error's type."""
    kind = str(getattr(exc, "kind", "") or "")
    aliases = {"overload": "overloaded", "api": "overloaded" if getattr(exc, "retryable", False) else "error",
               "refused": "refusal", "max_tokens": "truncated", "context_length": "too_long",
               "prompt_too_long": "too_long", "rate_limited": "rate_limit", "unreachable": "connection"}
    kind = aliases.get(kind, kind)
    if kind == "connection" and _is_timeout(exc):
        return "timeout"
    if kind in MESSAGES:
        return kind
    return "timeout" if _is_timeout(exc) else "error"


def _is_timeout(exc: BaseException) -> bool:
    seen: BaseException | None = exc
    for _ in range(4):
        if seen is None:
            return False
        if isinstance(seen, TimeoutError | asyncio.TimeoutError) or "timeout" in type(seen).__name__.lower():
            return True
        seen = seen.__cause__
    return False


def unavailable(exc: BaseException) -> AIUnavailable:
    kind = kind_of(exc)
    return AIUnavailable(kind, retryable=kind in ("timeout", "overloaded", "rate_limit", "connection", "empty"),
                         input_tokens=int(getattr(exc, "input_tokens", 0) or 0), output_tokens=int(getattr(exc, "output_tokens", 0) or 0),
                         model=str(getattr(exc, "model", "") or ""))


def plain(exc: BaseException) -> str:
    """A sentence for a member (chat reply, background job result) for any failure."""
    from .gateway import Paused, ProviderRefused

    if isinstance(exc, Paused | ProviderRefused):
        return "AI features are paused right now. Please try again later."
    if isinstance(exc, HTTPException) and isinstance(exc.detail, str) and exc.detail:
        text = exc.detail
        return text[:1].upper() + text[1:] + ("" if text.endswith((".", "!", "?")) else ".")
    return DEFAULT_MESSAGE if isinstance(exc, HTTPException) else GENERIC_CHAT
