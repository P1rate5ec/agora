"""Pure grading: deterministic graders and the parser of the AI grader's one-line answer.

`infra/exam-runner/exam_runner.py` carries the same rules for the group's own server (it must run with nothing
but Python installed); tests/houseexam/test_exam_runner.py keeps the two in step.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Callable

from .stats import bootstrap_ci, decide, paired_diff_ci, score_interval  # noqa: F401 - one import place for callers

# A number that stands on its own: not the exponent of "m/s^2", the "2" of "CO2" or the "-1" of "mol-1".
_NUM = re.compile(r"(?<![\w.^])(?<![\w.^]-)[-+]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?")
_POWER = re.compile(r"(?<=\d)\s*[x\u00d7*\u00b7]\s*10\s*\^\s*[{(]?\s*([-+]?\d+)\s*[})]?", re.IGNORECASE)
_SUPER = re.compile("[\u207a\u207b\u2070\u00b9\u00b2\u00b3\u2074-\u2079]+")
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
_LEAD = re.compile(r"^(?:(?:the\s+)?(?:final\s+)?answer(?:\s+is)?)\s*[:=]?\s+|^(?:final\s+)?answer\s*[:=]\s*", re.IGNORECASE)
_THINK = re.compile(r"<think(?:ing)?>.*?</think(?:ing)?>", re.DOTALL | re.IGNORECASE)
_SCORE = re.compile(r"\s*SCORE:\s*(0(?:\.\d+)?|1(?:\.0+)?)\s*")


def clean_output(output: str | None, canary: str = "") -> str:
    """What gets graded: the model's answer without its thinking and without the marker we added to the question."""
    text = _THINK.sub("", output or "")
    if canary:
        text = text.replace(f"[{canary}]", "").replace(canary, "")
    return text.strip()


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("\u2212", "-")
    text = re.sub(r"[*_`\"\u201c\u201d]", "", text).strip()
    return " ".join(text.casefold().split()).strip(" .")


def _last_line(text: str) -> str:
    lines = [x for x in text.splitlines() if x.strip()]
    return lines[-1] if lines else ""


def grade_exact(output: str, reference: str) -> float:
    """1 when the whole answer, or its last line (where models are told to put the final answer), is the reference."""
    want = norm(reference) or reference.strip()
    if not want or not output.strip():
        return 0.0
    last = _LEAD.sub("", re.sub(r"[*_`]", "", _last_line(output)).strip())
    got = {norm(output), norm(_last_line(output)), norm(last), output.strip()}
    return 1.0 if want in got else 0.0


def _numbers(text: str) -> list[float]:
    text = _SUPER.sub(lambda m: "^" + unicodedata.normalize("NFKC", m.group(0)), text)
    text = unicodedata.normalize("NFKC", text).replace("\u2212", "-")
    text = _POWER.sub(r"e\1", _THOUSANDS.sub("", text))  # "3.2 x 10^5" reads as 3.2e5
    return [float(m) for m in _NUM.findall(text)]


def grade_numeric(output: str, reference: str, tolerance: float = 0.0, relative: bool = False) -> float:
    """The last number on the last line that has one, compared within the tolerance."""
    got = next((nums[-1] for line in reversed(output.splitlines()) if (nums := _numbers(line))), None)
    if got is None or not math.isfinite(got):
        return 0.0
    want = float(reference)
    allowed = abs(want) * tolerance if relative else tolerance
    return 1.0 if abs(got - want) <= allowed + 1e-9 * max(1e-3, abs(want)) else 0.0


def parse_judge(text: str) -> float | None:
    """The AI grader must answer exactly one line, `SCORE: <0..1>`. Anything else: None, and a person grades it."""
    m = _SCORE.fullmatch(text or "")
    return float(m.group(1)) if m else None


def grade(item: dict, output: str, judge: Callable[[dict, str], float | None] | None = None) -> tuple[float | None, str]:
    """(score, how). A None score means a person still has to grade the answer."""
    kind = item.get("kind")
    if kind == "exact":
        return grade_exact(output, str(item["reference"])), "exact"
    if kind == "numeric":
        return grade_numeric(output, str(item["reference"]), float(item.get("tolerance") or 0),
                             bool(item.get("relative"))), "numeric"
    if judge is None:
        return None, "waiting"
    score = judge(item, output)
    return (None, "waiting") if score is None else (score, "judge")
