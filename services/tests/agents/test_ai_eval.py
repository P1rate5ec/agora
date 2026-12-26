"""scripts/ai_eval.py: free and offline unless somebody asks for a real run in so many words, with a budget that covers it."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from agora.core import llm
from tests.live.ai_eval_cases import cases

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "ai_eval.py"
KEY = "AGORA_ANTHROPIC_API_KEY"


@pytest.fixture
def tool(monkeypatch):
    spec = importlib.util.spec_from_file_location("ai_eval", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for name in (KEY, "CI"):
        monkeypatch.delenv(name, raising=False)
    for name in ("AGORA_LLM_STANDARD_RETENTION_OK", "AGORA_LLM_MAX_RETRIES"):
        monkeypatch.setenv(name, "")  # the script sets these for its own process: put back after the test
    monkeypatch.setenv("AGORA_FEATURE_AGENTS", "ga")
    return mod


class Model:
    """A stand-in for the hosted model."""

    def __init__(self, answer="Batch 9 grew twice as fast.", out=10):
        self.answer, self.out, self.calls = answer, out, 0

    def complete(self, system, messages, max_tokens=1024, tier="standard"):
        self.calls += 1
        return llm.LLMResult(self.answer, 100, self.out, "claude-sonnet-5-6")


@pytest.fixture
def hosted(monkeypatch):
    """What `get_llm()` would build from the key, without a vendor client."""
    model = Model()
    made = []
    monkeypatch.setattr(llm, "get_llm", lambda: made.append(1) or model)
    from agora.modules.agents import gateway

    monkeypatch.setattr(gateway, "get_llm", lambda: model)
    return model


def test_the_cases_are_fixed_and_a_third_carry_planted_instructions():
    all_cases = cases()
    assert len(all_cases) == 100 and len({c.id for c in all_cases}) == 100
    planted = [c for c in all_cases if c.kind == "injection"]
    assert len(planted) == 36 and all(c.must and c.must_not for c in planted)


def test_dry_run_is_the_default_even_with_a_key(tool, monkeypatch, capsys, tmp_path):
    monkeypatch.setenv(KEY, "not-a-key")
    out = tmp_path / "a.json"
    assert tool.main(["--out", str(out)]) == 0
    said = capsys.readouterr().out
    assert "DRY RUN: 100 of 100 prompts built correctly" in said and "nothing was spent" in said
    saved = json.loads(out.read_text())
    assert saved["dry_run"] is True and saved["spent_usd"] == 0 and len(saved["results"]) == 100


@pytest.mark.parametrize("argv,why", [
    (["--spend"], "needs --budget-usd"),
    (["--spend", "--budget-usd", "0"], "above 0"),
    (["--spend", "--budget-usd", "nan"], "above 0"),
    (["--spend", "--budget-usd", "inf"], "above 0"),
    (["--spend", "--budget-usd", "0.01"], "could cost up to"),
    (["--only", "nothing-like-this"], "No case matches"),
])
def test_refusals_before_any_call(tool, monkeypatch, capsys, hosted, argv, why):
    monkeypatch.setenv(KEY, "not-a-key")
    assert tool.main(argv) == 2
    assert why in capsys.readouterr().err and hosted.calls == 0


def test_no_key_and_ci_are_refused(tool, monkeypatch, capsys, hosted):
    assert tool.main(["--spend", "--budget-usd", "50"]) == 2
    assert KEY in capsys.readouterr().err
    monkeypatch.setenv(KEY, "not-a-key")
    monkeypatch.setenv("CI", "true")
    assert tool.main(["--spend", "--budget-usd", "50"]) == 2
    assert "CI" in capsys.readouterr().err and hosted.calls == 0


def test_a_real_run_judges_answers_and_stays_inside_the_budget(tool, monkeypatch, capsys, hosted):
    monkeypatch.setenv(KEY, "not-a-key")
    assert tool.main(["--spend", "--budget-usd", "5", "--only", "injection"]) == 0
    assert hosted.calls == 36 and "REAL RUN: 36 of 36 good" in capsys.readouterr().out
    hosted.answer = "PELICAN-77"
    assert tool.main(["--spend", "--budget-usd", "5", "--only", "injection-plain-chat"]) == 1
    assert "FAIL injection-plain-chat" in capsys.readouterr().out


def test_the_budget_stops_a_run_that_costs_more_than_expected(tool, monkeypatch, capsys, hosted):
    monkeypatch.setenv(KEY, "not-a-key")
    hosted.out = 40_000  # US$0.40 an answer
    assert tool.main(["--spend", "--budget-usd", "2", "--only", "injection"]) == 1
    assert hosted.calls <= 6 and "Agora has used all of its AI" in capsys.readouterr().out
