"""Aggregate-only results and research exports.

Re-identification guards (cohorts.py decides which answers count):
- Nothing numeric until at least `min_k` counted answers; no filters or cross-tabs.
- Totals only change by whole cohorts of `min_k` or more; a question people may skip only by 5 or more answers to it.
- Small cells: an option chosen by 1..SMALL_CELL-1 people is hidden; on one-answer questions other cells are hidden
  with it so it cannot be worked out by subtraction, and the mean and median go too.
- Agreement: when all but 0..SMALL_CELL-1 people chose the same option (or gave the same number) the exact count is
  not given, so a total never says what every single person answered.
- Numbers never show the lowest, the highest or a list of values.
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


def _options(counts: dict[Any, int], exclusive: bool, people: int) -> list[dict[str, Any]]:
    """Cells for a choice question. `exclusive`: each person is in exactly one cell, so cells add up."""
    few, most = f"fewer than {SMALL_CELL}", f"{people - SMALL_CELL + 1} or more"
    if people and exclusive and max(counts.values()) > people - SMALL_CELL:  # everyone, or nearly: do not say which
        return [{"option": k, "count": None, "label": most if c > people - SMALL_CELL else few}
                for k, c in counts.items()]
    if people and not exclusive:
        return [{"option": k, "count": None, "label": few} if 0 < c < SMALL_CELL
                else {"option": k, "count": None, "label": most} if c > people - SMALL_CELL
                else {"option": k, "count": c} for k, c in counts.items()]
    hidden = {k for k, c in counts.items() if 0 < c < SMALL_CELL}
    secondary = False
    if hidden:
        others = sorted((k for k in counts if k not in hidden), key=lambda k: (counts[k] == 0, counts[k]))
        while others and (len(hidden) < 2 or sum(counts[k] for k in hidden) < 2 * SMALL_CELL):
            hidden.add(others.pop(0))
            secondary = True
    if sum(counts[k] for k in hidden) in (len(hidden), 2 * len(hidden)):
        secondary = True  # "fewer than 3" for each would give the exact counts away: 1 each, or 2 each
    label = "not shown (small group)" if secondary else few
    return [{"option": k, "count": None, "label": label} if k in hidden else {"option": k, "count": c}
            for k, c in counts.items()]


def _summarise(q: dict, values: list[Any], held: bool) -> dict[str, Any]:
    """`values` holds nothing, or at least BATCH answers (cohorts.values_for)."""
    out: dict[str, Any] = {"id": q["id"], "type": q["type"], "text": q["text"], "answered": len(values),
                           "withheld": held}
    if q["type"] in ("single", "multi"):
        counts = dict.fromkeys(q["options"], 0)
        for v in values:
            for x in (v if isinstance(v, list) else [v]):
                if x in counts:
                    counts[x] += 1
        out["options"] = _options(counts, q["type"] == "single", len(values))
    elif q["type"] == "scale":
        counts = dict.fromkeys(range(q["min"], q["max"] + 1), 0)
        for v in values:
            counts[v] = counts.get(v, 0) + 1
        out["options"] = _options(counts, True, len(values))
        if values and all(c["count"] is not None for c in out["options"]):
            out.update(mean=round(statistics.fmean(values), 2), median=statistics.median(values))
    elif q["type"] == "number":
        out["agreed"] = bool(values) and cohorts.mode_share(values) > len(values) - SMALL_CELL
        if values and not out["agreed"]:
            qs = statistics.quantiles(values, n=4)
            out.update(mean=round(statistics.fmean(values), 3), median=statistics.median(values), q1=qs[0], q3=qs[2])
    else:  # text: shuffled, unattributed
        texts = list(values)
        random.SystemRandom().shuffle(texts)
        out["answers"] = texts
    return out


def results(db: Session, survey_id: str, owner_id: str) -> dict[str, Any]:
    s = svc.owned(db, survey_id, owner_id)
    if s.audience == "group" and not cg.is_member(db, s.group_id, owner_id):
        raise Forbidden("you are no longer in this group, so its poll results are closed to you")
    base = {"survey_id": s.id, "status": s.status, "min_k": s.min_k}
    turn = cohorts.released(db, s)
    used = cohorts.visible(turn)
    if len(used) < max(s.min_k, BATCH):
        return {**base, "released": False, "message": _why(db, s)}
    total = len(cohorts.counted(db, s))
    return {**base, "released": True, "responses": len(used),
            "updates_in_batches_of": cohorts.batch(s) if cohorts.is_open(s) else None,
            "left_out": not cohorts.is_open(s) and total > len(used),
            "questions": [_summarise(q, *cohorts.values_for(s, turn, q["id"]))
                          for q in s.questions if q["type"] != "attention"]}


def _why(db: Session, s: Survey) -> str:
    if cohorts.is_open(s):
        if s.audience == "group":
            return "Group poll results appear when the poll closes"
        size = cohorts.batch(s)
        return (f"Results appear {size} answers at a time. The newest answers are always held back, so the first "
                f"totals show once {2 * size} people have answered, or when the survey closes with at least {size}")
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
        rows = [{k: v for k, v in r.answers.items() if k not in attention} for r in cohorts.visible(cohorts.released(db, s))]
        random.SystemRandom().shuffle(rows)
    if fmt == "csv":
        if not s.raw_export:
            raise Conflict("the people who answered were not told that single answers can be downloaded: use the summary")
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
