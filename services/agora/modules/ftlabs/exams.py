"""The House Exam side of acceptance: which exams a plan may name and which runs count.

A run counts for a trained model when ALL of this holds: it is on the agreed exam and the agreed version of it, it
answered every question of that version, the exam did not leak, it was started after the model was finished, and it
names the model by its model tag (`model_tag`, made from the job and the SHA-256 of the weights). Built-in Agora models
never count. The tag is typed by the person who runs the exam, so it proves nothing by itself: one person from the
group and one from the lab both have to say that the run tested this model (`acceptance.record_eval`, `answer_eval`).
Then a group admin accepts the exact model. The record keeps who linked, who confirmed and who accepted, and no
payment follows from any of it.

`houseexam.api.exam_summary` / `exams_for_group` are used when they exist; until then an exam is known by its runs,
so it must have been run once (a baseline on the starting model) before a plan can name it."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, NotFound

from .common import aware, running
from .models import Engagement, TrainingJob


def available() -> bool:
    return running("houseexam")


def _api() -> Any:
    from agora.modules.houseexam import api

    return api


def _runs(db: Session, group_id: str) -> list[dict]:
    return [r for r in _api().runs_for_group(db, group_id) if r]


def _items(run: dict) -> set[str]:
    return {str(x.get("item_id")) for x in run.get("results") or []}


def exams_for(db: Session, group_id: str) -> list[dict]:
    """[{id, title, version, items: [ids], questions, last_score}] of exams this group can agree on (never an empty one)."""
    if not available():
        return []
    api = _api()
    listed = getattr(api, "exams_for_group", None)
    titles = {x["id"]: x for x in (listed(db, group_id) if listed else [])}
    out: dict[str, dict] = {}
    for r in sorted(_runs(db, group_id), key=lambda r: (r["exam_version"], r.get("created_at") or "")):
        cur = out.get(r["exam_id"])
        items = _items(r)
        if not items:
            continue
        # At the newest version, the fullest run tells which questions the exam has.
        if cur is None or r["exam_version"] > cur["version"] or len(items) >= len(cur["items"]):
            out[r["exam_id"]] = {"id": r["exam_id"], "version": r["exam_version"], "items": sorted(items),
                                 "title": titles.get(r["exam_id"], {}).get("title", ""), "last_run_at": r.get("created_at")}
    for e in out.values():
        e["questions"] = len(e["items"])
    return sorted(out.values(), key=lambda e: e.get("last_run_at") or "", reverse=True)


def require_exam(db: Session, group_id: str, exam_id: str) -> dict:
    exam = next((x for x in exams_for(db, group_id) if x["id"] == exam_id), None)
    if exam is None:
        raise BadRequest("Choose one of the group's own exams. It needs approved questions and one earlier run, for "
                         "example on the starting model.")
    return exam


def model_tag(job: TrainingJob) -> str:
    """The name to type as model name when the exam is run on this trained model."""
    return f"ftlab-{job.id[:8]}-{str((job.result or {}).get('weights_sha256') or '')[:12]}"


def why_not(e: Engagement, job: TrainingJob, run: dict) -> str:
    """Why `run` does not count for `job` under the current plan ("" when it counts)."""
    sha = (job.result or {}).get("weights_sha256")
    if job.status != "succeeded" or not sha:
        return "The model is not finished."
    if run.get("group_id") != e.group_id or run.get("exam_id") != e.acceptance_exam_id:
        return "It is a run of another exam."
    if run.get("exam_version") != e.acceptance_exam_version:
        return "The exam was changed after the plan was agreed. The lab can propose a new plan with the new version."
    if run.get("canary_leak"):
        return "The exam's questions may have leaked in this run."
    provider = str(run.get("provider") or "")
    if provider.startswith("builtin:") or (provider == "fake" and not job.practice):
        return "It tested a built-in model, not the trained one."
    if run.get("model_sha256") and run["model_sha256"] != sha:
        return "It tested another model."
    if run.get("model_label") != model_tag(job):
        return "It does not carry this model's tag."
    made = run.get("created_at")
    if made and job.finished_at and aware(datetime.fromisoformat(made)) < aware(job.finished_at):  # type: ignore[operator]
        return "It was run before this model was finished."
    if not set(e.acceptance_exam_items or []) <= _items(run) or not e.acceptance_exam_items:
        return "It did not answer every question of the agreed exam."
    return ""


def get_run(db: Session, e: Engagement, run_id: str) -> dict:
    run = _api().get_run(db, run_id) if available() else None
    if run is None or run.get("group_id") != e.group_id:
        raise NotFound("exam run not found for this group")
    return run


def newest_counting(db: Session, e: Engagement, job: TrainingJob) -> str:
    """Id of the latest run that counts for this model, so nobody picks the best of many tries. "" when none."""
    rows = [r for r in _runs(db, e.group_id) if r["exam_id"] == e.acceptance_exam_id and not why_not(e, job, r)]
    return max(rows, key=lambda r: r.get("created_at") or "")["id"] if rows else ""


def runs_for(db: Session, e: Engagement, job: TrainingJob) -> list[dict]:
    """Runs of the agreed exam, newest first, each with `why_not` (empty = it counts for this model)."""
    if not available() or not e.acceptance_exam_id:
        return []
    rows = [r for r in _runs(db, e.group_id) if r["exam_id"] == e.acceptance_exam_id]
    rows.sort(key=lambda r: r.get("created_at") or "", reverse=True)
    return [{"id": r["id"], "model_label": r["model_label"], "score": r["score"], "exam_version": r["exam_version"],
             "created_at": r.get("created_at"), "passes": r["score"] >= e.acceptance_threshold,
             "why_not": why_not(e, job, r)} for r in rows[:50]]
