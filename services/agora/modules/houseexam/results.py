"""What happens after the answers are in: grading by people, comparing two runs, and results from the group's own server."""
from __future__ import annotations

import hashlib
import json
from datetime import UTC, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow

from . import grading, items, providers, runs
from .models import Exam, ExamBundle, ExamRun
from .store import get_store

BUNDLE_DAYS = 14


# ---- grading by people ----
def grade_item(db: Session, exam: Exam, run_id: str, item_id: str, score: float) -> ExamRun:
    """A person grades a waiting answer, or corrects a mark they disagree with."""
    run = runs.get_run(db, exam, run_id, lock=True)
    if run.status not in ("needs_grading", "done"):
        raise Conflict("this run has no answers to grade yet")
    entry = next((r for r in run.results if r["item_id"] == item_id), None)
    if entry is None:
        raise NotFound("item not found")
    if run.self_reported and entry["score"] is not None:
        raise Conflict("marks uploaded from your own server cannot be changed here; run the exam again")
    changed = {**entry, "score": score, "passed": score >= 0.5, "graded_by": "person"}
    run.results = [changed if r["item_id"] == item_id else r for r in run.results]
    if all(r["score"] is not None for r in run.results):
        runs.settle(db, exam, run)
    db.flush()
    return run


def answers(db: Session, exam: Exam, run_id: str, waiting: bool, offset: int, limit: int) -> dict:
    """Question, reference and the model's answer side by side, for the people who grade."""
    run = runs.get_run(db, exam, run_id)
    rows = [r for r in run.results if not waiting or r["score"] is None]
    page = rows[offset:offset + limit]
    found = items.by_ids(db, exam.id, [r["item_id"] for r in page])
    store = get_store(exam.store_kind)
    out = []
    for r in page:
        item, content, answer = found.get(r["item_id"]), None, None
        try:
            content = items.content_of(db, exam, item) if item else None
            answer = store.get(db, exam.group_id, r["answer_ref"]).get("answer") if r.get("answer_ref") else None
        except LookupError:
            pass  # erased or damaged: shown as "not available"
        out.append({**public_entry(r), "kind": item.kind if item else "", "content": content, "answer": answer})
    return {"total": len(rows), "items": out}


def public_entry(r: dict) -> dict:
    return {k: v for k, v in r.items() if k not in ("answer_ref", "mark_later")}


# ---- comparing ----
def compare(db: Session, exam: Exam, current_run_id: str, candidate_run_id: str) -> dict:
    if current_run_id == candidate_run_id:
        raise BadRequest("choose two different runs")
    pair = [runs.get_run(db, exam, rid) for rid in (current_run_id, candidate_run_id)]
    if any(r.status != "done" for r in pair):
        raise Conflict("both runs must be finished and graded first")
    cur, cand = ({x["item_id"]: x["score"] for x in r.results if x["score"] is not None} for r in pair)
    out = grading.decide(cur, cand)
    out.update(current=run_dict(db, pair[0]), candidate=run_dict(db, pair[1]),
               items_left_out=len(set(cur) ^ set(cand)))
    return out


# ---- the group's own server (infra/exam-runner) ----
def _same_numbers(x: object) -> object:
    """0 and 0.0 are the same number: a browser saves the file with the first, Python writes the second."""
    if isinstance(x, dict):
        return {k: _same_numbers(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_same_numbers(v) for v in x]
    return float(x) if isinstance(x, int) and not isinstance(x, bool) else x


def digest_of(rows: list[dict]) -> str:
    """The runner computes the same over the file it loaded, so results always belong to these exact questions."""
    return hashlib.sha256(json.dumps(_same_numbers(rows), sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()


def export_for_runner(db: Session, exam: Exam, user_id: str) -> dict:
    """Approved questions, once per call, for infra/exam-runner. Needs the group's approval like any other provider."""
    if providers.GROUP_SERVER not in (exam.approved_providers or []):
        raise Forbidden("the group has not approved running this exam on its own server; an admin can approve it")
    rows, plan = [], []
    for it in items.approved_items(db, exam.id):
        rows.append({"id": it.id, **items.content_of(db, exam, it)})
        plan.append([it.id, it.version])
    if not rows:
        raise BadRequest("no approved items")
    b = ExamBundle(exam_id=exam.id, exam_version=exam.version, plan=plan, digest=digest_of(rows), issued_to=user_id,
                   expires_at=utcnow() + timedelta(days=BUNDLE_DAYS))
    db.add(b)
    db.flush()
    return {"bundle_id": b.id, "exam_id": exam.id, "exam_version": exam.version, "canary": exam.canary,
            "digest": b.digest, "expires_at": b.expires_at.isoformat(), "items": rows}


def ingest_runner_results(db: Session, exam: Exam, user_id: str, *, bundle_id: str, digest: str, model_label: str,
                          results: list[dict], endpoint_note: str = "", canary_leak: bool = False) -> ExamRun:
    """Store results produced on the group's own server. Agora cannot check that the marks are honest: the run is kept
    as `self_reported`, and other features use it only after a second member confirmed it. What can be checked is:
    the results quote one download (once), the exact questions of it, and one result for every question. When the
    answers are included, exact and numeric questions are marked again here."""
    if providers.GROUP_SERVER not in (exam.approved_providers or []):
        raise Forbidden("the group has not approved running this exam on its own server")
    b = db.scalars(select(ExamBundle).where(ExamBundle.id == bundle_id, ExamBundle.exam_id == exam.id)
                   .with_for_update().execution_options(populate_existing=True)).first()
    if b is None:
        raise NotFound("these results do not belong to a download of this exam")
    if b.used_run_id:
        raise Conflict("results for this download were already uploaded; download the questions again for a new run")
    expires = b.expires_at if b.expires_at.tzinfo else b.expires_at.replace(tzinfo=UTC)
    if expires < utcnow():
        raise Conflict("this download is too old; download the questions again")
    if digest != b.digest:
        raise BadRequest("the questions on your server are not the ones that were downloaded")
    versions = {i: v for i, v in b.plan}
    by_id = {r["item_id"]: r for r in results}
    if len(by_id) != len(results) or set(by_id) != set(versions):
        raise BadRequest("the results must have exactly one entry for every question of the download")
    found = items.by_ids(db, exam.id, versions)
    rows = [_ingest_one(db, exam, found.get(i), v, by_id[i]) for i, v in b.plan]
    run = ExamRun(exam_id=exam.id, exam_version=b.exam_version, model_label=model_label.strip()[:200],
                  provider=providers.GROUP_SERVER, consent_by=user_id, status="running", results=rows, plan=b.plan,
                  canary_leak=canary_leak, consent={"providers": [providers.GROUP_SERVER], "items": len(rows)},
                  note=endpoint_note.strip()[:500], self_reported=True, next_at=utcnow())
    db.add(run)
    db.flush()
    b.used_run_id = run.id
    runs._finish(db, exam, run, quiet=True)
    return run


def _ingest_one(db: Session, exam: Exam, item, version: int, r: dict) -> dict:
    answer, score, how = r.get("answer"), r.get("score"), str(r.get("graded_by") or "runner")
    if how == "needs_judge":
        score = None
    if answer is not None and item is not None and item.kind != "rubric":
        try:
            score, how = grading.grade(items.content_of(db, exam, item), grading.clean_output(answer, exam.canary))
        except LookupError:
            pass  # the text was erased since; keep the uploaded mark
    ref = runs._keep_answer(db, exam, answer) if answer else ""
    return runs._entry(item.id if item else r["item_id"], version, score, "waiting" if score is None else how[:20], ref)


def confirm_run(db: Session, exam: Exam, run_id: str, user_id: str) -> ExamRun:
    """A second pair of eyes on marks that came from the group's own server."""
    run = runs.get_run(db, exam, run_id, lock=True)
    if not run.self_reported or run.status != "done":
        raise Conflict("only finished results from your own server need confirming")
    if run.consent_by == user_id:
        raise Forbidden("another member has to confirm results you uploaded")
    run.confirmed_by = run.confirmed_by or user_id
    db.flush()
    return run


# ---- what clients see ----
def run_dict(db: Session, r: ExamRun, viewer_id: str | None = None) -> dict:
    """No question or answer text. `score` and `ci` are null until every answer has a mark."""
    marked = r.status == "done"
    return {"id": r.id, "exam_id": r.exam_id, "exam_version": r.exam_version, "model_label": r.model_label,
            "provider": r.provider, "provider_name": providers.name_of(db, r.provider), "status": r.status,
            "note": r.note, "score": r.score if marked else None,
            "ci": [r.ci_low, r.ci_high] if marked else [None, None], "canary_leak": r.canary_leak,
            "consent": r.consent, "results": [public_entry(x) for x in r.results], "ai_grading": r.ai_grading,
            "progress": {"answered": len(r.results), "total": len(r.plan) or len(r.results),
                         "waiting": sum(1 for x in r.results if x["score"] is None)},
            "self_reported": r.self_reported, "confirmed": r.confirmed_by is not None,
            "yours": viewer_id is not None and r.consent_by == viewer_id,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "finished_at": r.finished_at.isoformat() if r.finished_at else None}
