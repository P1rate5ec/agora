"""Short answers survive thinking: whatever length a module asks for, the provider gets room for thinking on top, the
budget reserves that room, and effort is always sent. A thinking model is imitated behind the real client."""
from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from agora.core import llm
from agora.core.llm_anthropic import AnthropicLLM
from agora.modules.agents import api as agents_api
from agora.modules.agents import runtime as rt
from agora.modules.agents.models import Usage

MODULES = Path(__file__).resolve().parents[2] / "agora" / "modules"
THINKS = {"low": 700, "medium": 2_500}


class ThinkingProvider:
    """Thinks first and counts it against max_tokens, as the hosted models do."""

    def __init__(self):
        self.asked: list[dict] = []
        self.messages = self
        self.beta = SimpleNamespace(messages=self)

    def create(self, **kw):
        self.asked.append(kw)
        left = kw["max_tokens"] - THINKS[kw["output_config"]["effort"]]
        text = "x " * 100 if left >= 100 else ""
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason="end_turn" if text else "max_tokens",
                               model=kw["model"], usage=SimpleNamespace(input_tokens=10, output_tokens=THINKS[kw["output_config"]["effort"]] + 100))


def _asked_lengths() -> set[int]:
    """Every fixed max_tokens a module passes on its way to the gateway."""
    found = set()
    for path in MODULES.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.keyword) and node.arg == "max_tokens" and isinstance(node.value, ast.Constant):
                found.add(node.value.value)
    return found


def test_the_scan_finds_the_short_ones():
    assert {200, 400} <= _asked_lengths()


@pytest.mark.parametrize("tier", ["fast", "standard", "deep"])
@pytest.mark.parametrize("length", sorted(_asked_lengths() | {100, 120}))
def test_every_length_a_module_asks_for_gets_an_answer(db, tier, length):
    provider = ThinkingProvider()
    llm.set_llm(AnthropicLLM(client=provider))
    assert agents_api.ask_llm(db, None, "test.room", "SYS", [{"role": "user", "content": "q"}], tier=tier, max_tokens=length)
    sent = provider.asked[-1]
    assert sent["max_tokens"] == llm.request_max_tokens(length, tier) and sent["output_config"]["effort"] == ("low" if tier == "fast" else "medium")
    assert db.scalars(select(Usage)).one().output_tokens > 100  # thinking is billed and booked


def test_the_budget_holds_back_the_thinking_too(db):
    llm.set_llm(AnthropicLLM(client=ThinkingProvider()))
    rt.set_budget(db, "owner", "u1", daily_tokens=llm.request_max_tokens(120, "standard") - 1)
    with pytest.raises(rt.BudgetExceeded):
        agents_api.ask_llm(db, "u1", "test.room", "SYS", [{"role": "user", "content": "q"}], max_tokens=120)
