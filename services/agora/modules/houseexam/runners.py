"""ModelRunner: anything that can answer a question. Item text and model output are untrusted.

- FakeRunner: tests and local development only.
- BuiltinTierRunner: Agora's built-in AI tiers via `agents.api.ask_llm` (budget-checked, zero-retention providers only).
- EndpointRunner: an OpenAI-compatible or Anthropic endpoint on the public internet, called through `outbound.py`.

`instant` runners answer from memory: a run with one finishes inside the request; every other run is done by the
worker (runs.py).
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from sqlalchemy.orm import Session

from . import outbound

TIERS = ("fast", "standard", "deep")
MAX_ANSWER = 20_000
ANSWER_SYSTEM = ("You are sitting a private exam. Answer the question in the user message as precisely as you can. "
                 "Give the final answer on the last line.")


class ModelRunner(Protocol):
    provider: str
    label: str

    def answer(self, question: str) -> str: ...


@dataclass
class FakeRunner:
    answers: dict[str, str] = field(default_factory=dict)
    default: str = ""
    responder: Callable[[str], str] | None = None
    label: str = "fake-model"
    provider: str = "fake"
    seen: list[str] = field(default_factory=list)
    instant: bool = True

    def answer(self, question: str) -> str:
        self.seen.append(question)
        if question in self.answers:
            return self.answers[question]
        return self.responder(question) if self.responder else self.default


@dataclass
class BuiltinTierRunner:
    db: Session
    owner_id: str
    group_id: str | None = None
    tier: str = "standard"

    @property
    def provider(self) -> str:
        return f"builtin:{self.tier}"

    @property
    def label(self) -> str:
        return f"agora-{self.tier}"

    def answer(self, question: str) -> str:
        from agora.modules.agents import api as agents_api

        msg = agents_api.wrap_untrusted("exam question", question)
        return agents_api.ask_llm(self.db, self.owner_id, "houseexam.answer", ANSWER_SYSTEM,
                                  [{"role": "user", "content": msg}], tier=self.tier, group_id=self.group_id,
                                  confidential=True, standing_rules=False)


@dataclass
class EndpointRunner:
    endpoint_id: str
    api_style: str  # openai | anthropic
    base_url: str
    model: str
    api_key: str = field(default="", repr=False)
    system: str = ANSWER_SYSTEM

    @property
    def provider(self) -> str:
        return f"endpoint:{self.endpoint_id}"

    @property
    def label(self) -> str:
        return self.model

    def answer(self, question: str) -> str:
        """The model's text. Raises outbound.EndpointError with a plain sentence when there is none."""
        ask = [{"role": "user", "content": question}]
        if self.api_style == "anthropic":
            headers = {"anthropic-version": "2023-06-01"} | ({"x-api-key": self.api_key} if self.api_key else {})
            doc = outbound.post_json(f"{self.base_url}/v1/messages", headers,
                                     {"model": self.model, "max_tokens": 2048, "system": self.system, "messages": ask})
            text = _anthropic_text(doc)
        else:
            headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
            doc = outbound.post_json(f"{self.base_url}/v1/chat/completions", headers,
                                     {"model": self.model, "messages": [{"role": "system", "content": self.system}, *ask]})
            text = _openai_text(doc)
        if text is None:
            raise outbound.EndpointError("the model's server sent an answer Agora could not read")
        return text[:MAX_ANSWER]


def _join(blocks: Any) -> str | None:
    if isinstance(blocks, str):
        return blocks
    if not isinstance(blocks, list):
        return None
    return "".join(str(b.get("text") or "") for b in blocks if isinstance(b, dict))


def _anthropic_text(doc: dict[str, Any]) -> str | None:
    return _join(doc.get("content"))


def _openai_text(doc: dict[str, Any]) -> str | None:
    choices = doc.get("choices")
    first = choices[0] if isinstance(choices, list) and choices else None
    message = first.get("message") if isinstance(first, dict) else None
    return _join(message.get("content")) if isinstance(message, dict) else None
