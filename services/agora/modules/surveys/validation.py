"""Question and answer validation, the content filter, and input clean-up."""
from __future__ import annotations

import math
import re
from typing import Any

from fastapi import HTTPException

from agora.core.errors import BadRequest

QUESTION_TYPES = {"single", "multi", "scale", "number", "text", "attention"}
MAX_QUESTIONS = 40
MAX_NUMBER = 1e12
_QID = re.compile(r"[A-Za-z0-9_-]{1,32}\Z")


def check_text(*texts: str) -> None:
    try:
        from agora.modules.moderation import api as mod
    except ImportError as exc:  # the content filter cannot run: refuse rather than publish unchecked text
        raise HTTPException(status_code=503, detail="the safety check is unavailable; try again later") from exc
    for t in texts:
        if t:
            ok, reasons = mod.check_text(t)
            if not ok:
                raise BadRequest("text refused by the content filter: " + ", ".join(reasons))


def _number(v: Any) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v) and abs(v) <= MAX_NUMBER


def _whole(v: Any, default: int, what: str) -> int:
    if v is None:
        return default
    if not _number(v) or v != int(v):
        raise BadRequest(f"{what} must be a whole number")
    return int(v)


def validate_questions(questions: list[dict]) -> list[dict]:
    if not questions or len(questions) > MAX_QUESTIONS:
        raise BadRequest(f"a survey needs 1 to {MAX_QUESTIONS} questions")
    out, seen = [], set()
    for i, q in enumerate(questions):
        n = f"question {i + 1}"
        qtype = q.get("type")
        text = str(q.get("text") or "").strip()
        if not isinstance(qtype, str) or qtype not in QUESTION_TYPES:
            raise BadRequest(f"{n}: unknown type")
        if not 1 <= len(text) <= 500:
            raise BadRequest(f"{n}: text must be 1 to 500 characters")
        qid = str(q.get("id") or f"q{i + 1}")
        if not _QID.match(qid):
            raise BadRequest(f"{n}: the id may use letters, digits, - and _")
        if qid in seen:
            raise BadRequest(f"duplicate question id {qid}")
        seen.add(qid)
        clean: dict[str, Any] = {"id": qid, "type": qtype, "text": text, "required": bool(q.get("required", True))}
        if qtype in ("single", "multi", "attention"):
            raw = q.get("options")
            if not isinstance(raw, list) or len(raw) > 50:
                raise BadRequest(f"{n}: 2 to 12 distinct options")
            opts = [str(o).strip()[:200] for o in raw if str(o).strip()]
            if not 2 <= len(opts) <= 12 or len(set(opts)) != len(opts):
                raise BadRequest(f"{n}: 2 to 12 distinct options")
            clean["options"] = opts
            if qtype == "attention":
                if q.get("expected") not in opts:
                    raise BadRequest(f"{n}: attention check needs an expected option")
                clean["expected"] = q["expected"]
                clean["required"] = True
        elif qtype == "scale":
            lo, hi = _whole(q.get("min"), 1, f"{n}: lowest"), _whole(q.get("max"), 5, f"{n}: highest")
            if not (0 <= lo < hi <= 10):
                raise BadRequest(f"{n}: scale must be within 0..10")
            labels = q.get("labels") or []
            clean.update(min=lo, max=hi, labels=[str(x)[:60] for x in labels][:2] if isinstance(labels, list) else [])
        elif qtype == "number":
            lo, hi = q.get("min"), q.get("max")
            if any(v is not None and not _number(v) for v in (lo, hi)) or (lo is not None and hi is not None and lo > hi):
                raise BadRequest(f"{n}: lowest and highest must be numbers, lowest first")
            clean.update(min=lo, max=hi)
        out.append(clean)
    check_text(*[q["text"] for q in out], *[o for q in out for o in q.get("options", [])],
               *[x for q in out for x in q.get("labels", [])])
    return out


def check_answer(q: dict, a: Any) -> Any:
    t, label = q["type"], f"\u201c{q['text']}\u201d"
    if t in ("single", "attention"):
        if not isinstance(a, str) or a not in q["options"]:
            raise BadRequest(f"{label}: pick one of the options")
        return a
    if t == "multi":
        if not isinstance(a, list) or not a or len(a) > 50 or any(not isinstance(x, str) or x not in q["options"] for x in a):
            raise BadRequest(f"{label}: pick from the options")
        return sorted(set(a), key=q["options"].index)
    if t == "scale":
        if not isinstance(a, int) or isinstance(a, bool) or not q["min"] <= a <= q["max"]:
            raise BadRequest(f"{label}: choose {q['min']} to {q['max']}")
        return a
    if t == "number":
        if not _number(a):
            raise BadRequest(f"{label}: a number is required")
        if (q.get("min") is not None and a < q["min"]) or (q.get("max") is not None and a > q["max"]):
            raise BadRequest(f"{label}: out of range")
        return a
    if not isinstance(a, str):
        raise BadRequest(f"{label}: write your answer as text")
    text = a.strip()[:2000]
    check_text(text)
    return text
