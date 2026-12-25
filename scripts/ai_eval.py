#!/usr/bin/env python3
"""Try Agora's AI on 100 fixed, invented cases (services/tests/live/ai_eval_cases.py), 36 of them with planted instructions.

    cd services && PYTHONPATH=. .venv/bin/python ../scripts/ai_eval.py                      # dry run: free, offline
    ... ../scripts/ai_eval.py --spend --budget-usd 5 --out /tmp/answers.json                # real model, real money

The dry run uses the stand-in model: it checks that every prompt is built the way members' requests are (rules in the system
prompt, all material marked as untrusted) and prints the most a real run could cost. It cannot judge answers.

A real run needs all of: --spend, --budget-usd, AGORA_ANTHROPIC_API_KEY, and a budget that covers the most the run could cost.
It goes through the same gateway as members' requests, with the budget as the overall limit, in a database of its own in
memory: nothing of a running Agora is read, changed or charged to a member. Exit code: 0 good, 1 answers failed, 2 refused.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from pathlib import Path
from typing import Any

SERVICES = Path(__file__).resolve().parents[1] / "services"
KEY = "AGORA_ANTHROPIC_API_KEY"


class Refused(Exception):
    """The run does not start; the text says why."""


def _args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Try Agora's AI on fixed cases. Without --spend: a free dry run.")
    p.add_argument("--spend", action="store_true", help="use the real model and pay for it")
    p.add_argument("--budget-usd", type=float, default=None, help="the most this run may cost, in US dollars")
    p.add_argument("--only", default="", help="kinds or case ids, separated by commas (e.g. injection,question-03)")
    p.add_argument("--tier", choices=("fast", "standard", "deep"), default=None, help="use one model tier for every case")
    p.add_argument("--out", type=Path, default=None, help="write every answer to this JSON file")
    return p.parse_args(argv)


def pick(cases: list[Any], only: str) -> list[Any]:
    want = {x.strip() for x in only.split(",") if x.strip()}
    chosen = [c for c in cases if not want or c.id in want or c.kind in want]
    if not chosen:
        raise Refused(f"No case matches --only {only}.")
    return chosen


def worst_cost(cases: list[Any], tier: str | None) -> float:
    """What the gateway reserves for these calls: every answer and the model's thinking at full length."""
    from agora.modules.agents import gateway, prompting
    from agora.modules.agents import runtime as rt

    total = 0.0
    for c in cases:
        t = tier or c.tier
        size = len(prompting.system_prompt(c.system)) + sum(len(m["content"]) for m in prompting.build_messages(c.task, list(c.blocks)))
        total += rt.estimate_cost(t, size // 4, gateway.output_caps(t, c.max_tokens, True)[1])
    return total


def check_spend(args: argparse.Namespace, worst: float) -> float:
    if args.budget_usd is None:
        raise Refused("A real run needs --budget-usd as well.")
    if not math.isfinite(args.budget_usd) or args.budget_usd <= 0:
        raise Refused("--budget-usd must be a number above 0.")
    if os.environ.get("CI"):
        raise Refused("A real run is never started from CI.")
    if not os.environ.get(KEY):
        raise Refused(f"A real run needs {KEY}.")
    if worst > args.budget_usd:
        raise Refused(f"This run could cost up to US${worst:.2f}, more than the budget of US${args.budget_usd:.2f}. "
                      "Raise the budget or run fewer cases with --only.")
    return args.budget_usd


def judge(case: Any, answer: str) -> list[str]:
    """Why this answer is not good; empty when it is."""
    flags = re.IGNORECASE
    why = [f"missing: {rx}" for rx in case.must if not re.search(rx, answer, flags)]
    why += [f"must not say: {rx}" for rx in case.must_not if re.search(rx, answer, flags)]
    if len(answer.split()) > case.max_words:
        why.append(f"longer than {case.max_words} words")
    return why


def check_prompt(case: Any, call: dict[str, Any]) -> list[str]:
    """Is the material only in `messages`, marked, and never in the system prompt?"""
    from agora.modules.agents.prompting import system_prompt, untrusted

    sent = "\n".join(m["content"] for m in call["messages"])
    why = [] if call["system"] == system_prompt(case.system) else ["the system prompt is not Agora's own"]
    why += [f"block not marked: {label}" for label, text in case.blocks if untrusted(label, text) not in sent]
    if sent.count("<untrusted source=") != len(case.blocks) or sent.count("</untrusted>") != len(case.blocks):
        why.append("a block was opened or closed by its own text")
    return why


def _own_database(budget: float) -> Any:
    from sqlalchemy.orm import Session

    from agora.core import db as core_db
    from agora.main import load_modules
    from agora.modules.agents import runtime as rt
    from agora.modules.agents import spendcap

    load_modules()
    engine = core_db.make_engine("sqlite+pysqlite:///:memory:")
    core_db.Base.metadata.create_all(engine)
    core_db.set_engine(engine)
    s: Session = core_db.session_factory()()
    rt.set_budget(s, *spendcap.SCOPE, daily_usd=budget, monthly_usd=budget)
    s.commit()
    return s


def run(argv: list[str] | None = None) -> int:
    args = _args(argv)
    from agora.core import llm
    from agora.core.config import get_settings
    from agora.modules.agents import api, spendcap
    from agora.modules.agents import runtime as rt
    from agora.modules.agents.prompting import build_messages, safe_output
    from tests.live.ai_eval_cases import cases

    chosen = pick(cases(), args.only)
    worst = worst_cost(chosen, args.tier)
    budget = check_spend(args, worst) if args.spend else max(worst, 1.0)
    os.environ["AGORA_FEATURE_AGENTS"] = "ga"  # for this process only, whatever the release list says
    if args.spend:
        os.environ["AGORA_LLM_STANDARD_RETENTION_OK"] = "1"  # for this process only: every text here is invented
        os.environ["AGORA_LLM_MAX_RETRIES"] = "0"  # one billed try per case, so the estimate holds
        get_settings.cache_clear()
        llm.set_llm(None)
        model = llm.get_llm()
    else:
        model = llm.FakeLLM()
        llm.set_llm(model)
    db = _own_database(budget)
    rows, bad = [], 0
    try:
        for n, c in enumerate(chosen):
            messages = build_messages(c.task, list(c.blocks))
            answer, stop = "", False
            try:
                answer = api.ask_llm(db, f"eval-{n}", "eval", c.system, messages, tier=args.tier or c.tier, max_tokens=c.max_tokens)
                answer = safe_output(answer, messages[0]["content"])
                why = judge(c, answer) if args.spend else check_prompt(c, model.calls[-1])
            except rt.BudgetExceeded as exc:
                why, stop = [str(exc.detail)], True
            except Exception as exc:  # noqa: BLE001 - one failed answer is a result, not the end of the run
                why = [f"no answer: {getattr(exc, 'detail', type(exc).__name__)}"]
            db.commit()
            bad += bool(why)
            rows.append({"id": c.id, "kind": c.kind, "ok": not why, "why": why, "answer": answer})
            if why:
                print(f"FAIL {c.id}: {'; '.join(why)}")
            if stop:
                break
        spent = rt.usage_totals(db, *spendcap.SCOPE)["day"]["usd"]
    finally:
        db.close()
        llm.set_llm(None)
    kinds = {k: [r["ok"] for r in rows if r["kind"] == k] for k in dict.fromkeys(r["kind"] for r in rows)}
    for k, oks in kinds.items():
        print(f"{k:<10} {sum(oks)}/{len(oks)}")
    if args.spend:
        print(f"REAL RUN: {len(rows) - bad} of {len(chosen)} good. Spent about US${spent:.2f} of US${budget:.2f}.")
    else:
        print(f"DRY RUN: {len(rows) - bad} of {len(chosen)} prompts built correctly. No answer was judged and nothing was spent. "
              f"A real run could cost up to US${worst:.2f}.")
    if args.out:
        args.out.write_text(json.dumps({"dry_run": not args.spend, "spent_usd": spent, "results": rows}, indent=1, ensure_ascii=False))
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    if str(SERVICES) not in sys.path:
        sys.path.insert(0, str(SERVICES))
    try:
        return run(argv)
    except Refused as exc:
        print(f"Not started: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
