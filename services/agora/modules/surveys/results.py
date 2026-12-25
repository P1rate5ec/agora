"""Aggregate-only results and research exports.

Re-identification guards (cohorts.py decides which answers count):
- Nothing numeric until at least `min_k` counted answers; no filters or cross-tabs.
- Totals only change by whole cohorts of 5 or more.
- Small cells: an option chosen by 1..SMALL_CELL-1 people is hidden; on one-answer questions other cells are hidden
  with it so it cannot be worked out by subtraction, and the mean and median go too.
- Numbers and free text need at least BATCH answers to that question; numbers never show min, max or single values.
- Raw rows: only after close, only if respondents were told (`raw_export`), shuffled, no ids or times.
"""
from __future__ import annotations

import csv
import io
import json
import random
import statistics
from typing import Any

from sqlalchemy.orm import Session

from agora.core import groups as cg
from agora.core.errors import Conflict, Forbidden

from . import cohorts
from . import service as svc
from .cohorts import BATCH
from .models import Survey

SMALL_CELL = 3


def _options(counts: dict[Any, int], exclusive: bool) -> list[dict[str, Any]]:
    """Cells for a choice question. `exclusive`: each person is in exactly one cell, so cells add up."""
    hidden = {k for k, c in counts.items() if 0 < c < SMALL_CELL}
    secondary = False
    if hidden and exclusive:
        others = sorted((k for k in counts if k not in hidden), key=lambda k: (counts[k] == 0, counts[k]))
        while others and (len(hidden) < 2 or sum(counts[k] for k in hidden) < 2 * SMALL_CELL):
            hidden.add(others.pop(0))
            secondary = True
    label = "not shown (small group)" if secondary else f"fewer than {SMALL_CELL}"
    return [{"option": k, "count": None, "label": label} if k in hidden else {"option": k, "count": c}
            for k, c in counts.items()]


def _summarise(q: dict, values: list[Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"id": q["id"], "type": q["type"], "text": q["text"], "answered": len(values)}
    if q["type"] in ("single", "multi"):
        counts = dict.fromkeys(q["options"], 0)
        for v in values:
            for x in (v if isinstance(v, list) else [v]):
                if x in counts:
                    counts[x] += 1
        out["options"] = _options(counts, q["type"] == "single")
    elif q["type"] == "scale":
        counts = dict.fromkeys(range(q["min"], q["max"] + 1), 0)
        for v in values:
            counts[v] = counts.get(v, 0) + 1
        out["options"] = _options(counts, True)
        if len(values) >= BATCH and all(c["count"] is not None for c in out["options"]):
            out.update(mean=round(statistics.fmean(values), 2), median=statistics.median(values))
    elif q["type"] == "number":
        if len(values) >= BATCH:
            qs = statistics.quantiles(values, n=4)
            out.update(mean=round(statistics.fmean(values), 3), median=statistics.median(values), q1=qs[0], q3=qs[2])
    else:  # text: shuffled, unattributed
        texts = [v for v in values if v] if len(values) >= BATCH else []
        random.SystemRandom().shuffle(texts)
        out["answers"] = texts
        out["withheld"] = 0 < len(values) < BATCH
    return out


def results(db: Session, survey_id: str, owner_id: str) -> dict[str, Any]:
    s = svc.owned(db, survey_id, owner_id)
    if s.audience == "group" and not cg.is_member(db, s.group_id, owner_id):
        raise Forbidden("you are no longer in this group, so its poll results are closed to you")
    base = {"survey_id": s.id, "status": s.status, "min_k": s.min_k}
    used = cohorts.visible(db, s)
    if len(used) < s.min_k:
        return {**base, "released": False, "message": _why(db, s)}
    total = len(cohorts.counted(db, s))
    return {**base, "released": True, "responses": len(used),
            "updates_in_batches_of": BATCH if cohorts.is_open(s) else None,
            "left_out": not cohorts.is_open(s) and total > len(used),
            "questions": [_summarise(q, [r.answers[q["id"]] for r in used if q["id"] in r.answers])
                          for q in s.questions if q["type"] != "attention"]}


def _why(db: Session, s: Survey) -> str:
    if cohorts.is_open(s):
        if s.audience == "group":
            return "Group poll results appear when the poll closes"
        return (f"Results appear in groups of {BATCH}, once at least {s.min_k} answers can be shown. The newest "
                "answers are held back until the next group is full or the survey closes")
    if len(cohorts.counted(db, s)) >= s.min_k:
        return ("Some respondents removed their answers, and showing the rest would reveal what they had said, "
                "so results are withheld")
    return f"Fewer than {s.min_k} people answered, so no results can be shown"


def safe_cell(v: Any) -> Any:
    """Stop spreadsheet formula injection from free-text answers and titles."""
    if isinstance(v, str) and (v[:1] in ("\t", "\r", "\n") or v.lstrip()[:1] in ("=", "+", "-", "@", "|")):
        return "'" + v
    return v


def export(db: Session, survey_id: str, owner_id: str, fmt: str = "json") -> tuple[str, str]:
    """(media_type, body). Closed surveys only. Always includes the survey record for ethics files."""
    s = svc.owned(db, survey_id, owner_id)
    if s.status != "closed":
        raise Conflict("close the survey before exporting")
    summary = results(db, survey_id, owner_id)
    if not summary["released"]:
        raise Conflict("nothing can be exported without risking re-identification: " + summary["message"])
    attention = {q["id"] for q in s.questions if q["type"] == "attention"}
    ids = [q["id"] for q in s.questions if q["id"] not in attention]
    rows: list[dict] = []
    if s.raw_export:
        rows = [{k: v for k, v in r.answers.items() if k not in attention} for r in cohorts.visible(db, s)]
        random.SystemRandom().shuffle(rows)
    if fmt == "csv":
        if not s.raw_export:
            raise Conflict("respondents were not told about row-level export; use the JSON summary")
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow([safe_cell(i) for i in ids])
        for r in rows:
            w.writerow([safe_cell("; ".join(map(str, r[i])) if isinstance(r.get(i), list) else r.get(i, ""))
                        for i in ids])
        return "text/csv", buf.getvalue()
    record = {"title": s.title, "description": s.description, "consent_text": s.consent_text, "ethics": s.ethics,
              "questions": s.questions, "targeting": s.targeting, "min_k": s.min_k, "retention_days": s.retention_days,
              "opened": s.opens_at.date().isoformat() if s.opens_at else None,
              "closed": s.closes_at.date().isoformat() if s.closes_at else None}
    body = {"survey": record, "summary": summary, "rows": rows if s.raw_export else None}
    return "application/json", json.dumps(body, default=str)
