"""House Exam: creating and looking after exams. Questions: items.py. Models: providers.py. Runs: runs.py, results.py.
The names other code uses (`make_runner`, `run_exam`, ...) are importable from here."""
from __future__ import annotations

import secrets

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.groups import get_group, groups_of, membership, require_group_admin, require_member

from . import items, providers, runs
from .items import add_item, content_of, draft_items, item_dict, keep_as_test, retire_item, review_item  # noqa: F401
from .models import Exam, ExamBundle, ExamItem, ExamRun
from .providers import make_runner, set_runner_override  # noqa: F401
from .runs import _judge_override, run_exam  # noqa: F401
from .store import get_store, key_ref_for

MAX_EXAMS = 50  # per group
item_content = content_of


def get_exam(db: Session, exam_id: str, user_id: str) -> Exam:
    exam = db.get(Exam, exam_id)
    if exam is None:
        raise NotFound("exam not found")
    require_member(db, exam.group_id, user_id)
    return exam


def get_open_exam(db: Session, exam_id: str, user_id: str) -> Exam:
    """For changes: an archived group is read-only."""
    exam = get_exam(db, exam_id, user_id)
    if get_group(db, exam.group_id).status == "archived":
        raise Conflict("this group is archived")
    return exam


def get_exam_admin(db: Session, exam_id: str, user_id: str) -> Exam:
    exam = get_open_exam(db, exam_id, user_id)
    require_group_admin(db, exam.group_id, user_id)
    return exam


def create_exam(db: Session, group_id: str, user_id: str, title: str, approved_providers: list[str] | None = None,
                store_kind: str = "local") -> Exam:
    """Any member can start an exam. Only a group admin approves who may see its questions, here as later."""
    member = require_member(db, group_id, user_id)
    if get_group(db, group_id).status == "archived":
        raise Conflict("this group is archived")
    if not title.strip():
        raise BadRequest("give the exam a name")
    if store_kind not in ("local", "group_server"):
        raise BadRequest("store must be local or group_server")
    if store_kind == "group_server" and not group_has_workspace(db, group_id):
        raise BadRequest("group-server storage needs a live group workspace")
    if (db.scalar(select(func.count(Exam.id)).where(Exam.group_id == group_id)) or 0) >= MAX_EXAMS:
        raise Conflict(f"a group can have {MAX_EXAMS} exams; delete one first")
    asked = providers.clean_providers(db, group_id, approved_providers or [])
    if asked and member.role != "admin" and asked != providers.default_providers():
        raise Forbidden("only a group admin can approve who may see the questions")
    exam = Exam(group_id=group_id, title=title.strip(), created_by=user_id, key_ref=key_ref_for(group_id),
                canary=f"AGORA-CANARY-{secrets.token_hex(8)}", store_kind=store_kind,
                approved_providers=asked if approved_providers is not None else providers.default_providers())
    db.add(exam)
    db.flush()
    events.publish(db, "houseexam.exam_created", {"exam_id": exam.id, "group_id": group_id})
    return exam


def group_has_workspace(db: Session, group_id: str) -> bool:
    from agora.core import release

    if not release.is_running("workspaces"):
        return False
    try:
        from agora.modules.workspaces import api as ws_api
    except ImportError:
        return False
    return ws_api.workspace_for_group(db, group_id) is not None


def update_exam(db: Session, exam: Exam, title: str | None, current_run_id: str | None) -> Exam:
    """Rename, or record which model the group uses now (taken from one of the exam's finished runs)."""
    exam = items.lock_exam(db, exam)
    if title is not None:
        if not title.strip():
            raise BadRequest("give the exam a name")
        exam.title = title.strip()
    if current_run_id is not None:
        run = runs.get_run(db, exam, current_run_id)
        if run.status != "done":
            raise Conflict("choose a finished run")
        exam.current_model = run.model_label
    db.flush()
    return exam


def set_providers(db: Session, exam: Exam, approved: list[str]) -> Exam:
    exam = items.lock_exam(db, exam)
    exam.approved_providers = providers.clean_providers(db, exam.group_id, approved)
    db.flush()
    return exam


def delete_exam(db: Session, exam: Exam) -> None:
    """Questions, answers, runs and downloads go for good."""
    exam = items.lock_exam(db, exam)
    store = get_store(exam.store_kind)
    # locked: an answer the worker is storing at this moment is waited for, then erased with the others
    all_runs = (select(ExamRun).where(ExamRun.exam_id == exam.id).order_by(ExamRun.id).with_for_update()
                .execution_options(populate_existing=True))
    refs = [r for r in db.scalars(select(ExamItem.store_ref).where(ExamItem.exam_id == exam.id)) if r]
    refs += [x["answer_ref"] for r in db.scalars(all_runs)
             for x in r.results if x.get("answer_ref")]
    for ref in refs:
        store.delete(db, exam.group_id, ref)
    for table in (ExamBundle, ExamRun, ExamItem):
        db.execute(delete(table).where(table.exam_id == exam.id))
    db.delete(exam)
    db.flush()


# ---- what clients see ----
def _item_counts(db: Session, exam_ids: list[str]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for eid, status, n in db.execute(select(ExamItem.exam_id, ExamItem.status, func.count(ExamItem.id))
                                     .where(ExamItem.exam_id.in_(exam_ids)).group_by(ExamItem.exam_id, ExamItem.status)):
        out.setdefault(eid, {})[status] = int(n)
    return out


def _run_counts(db: Session, exam_ids: list[str]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for eid, status, n in db.execute(select(ExamRun.exam_id, ExamRun.status, func.count(ExamRun.id))
                                     .where(ExamRun.exam_id.in_(exam_ids)).group_by(ExamRun.exam_id, ExamRun.status)):
        out.setdefault(eid, {})[status] = int(n)
    return out


def exam_dict(e: Exam) -> dict:
    return {"id": e.id, "group_id": e.group_id, "title": e.title, "version": e.version, "store_kind": e.store_kind,
            "approved_providers": e.approved_providers, "canary": e.canary, "current_model": e.current_model,
            "created_at": e.created_at.isoformat() if e.created_at else None}


def summaries(db: Session, exams: list[Exam], viewer_id: str) -> list[dict]:
    ids = [e.id for e in exams]
    names = {g.id: g.name for g in groups_of(db, viewer_id)}
    item_n, run_n = _item_counts(db, ids), _run_counts(db, ids)
    out = []
    for e in exams:
        i, r = item_n.get(e.id, {}), run_n.get(e.id, {})
        out.append({**exam_dict(e), "group_name": names.get(e.group_id, ""),
                    "questions": {"approved": i.get("approved", 0), "draft": i.get("draft", 0)},
                    "runs": {"open": sum(r.get(s, 0) for s in runs.OPEN), "needs_grading": r.get("needs_grading", 0),
                             "done": r.get("done", 0), "failed": r.get("failed", 0)}})
    return out


def list_exams(db: Session, user_id: str, group_id: str | None = None) -> list[dict]:
    """Every exam of the member's groups, newest first."""
    mine = [g.id for g in groups_of(db, user_id)]
    if group_id is not None:
        require_member(db, group_id, user_id)
        mine = [group_id]
    if not mine:
        return []
    rows = list(db.scalars(select(Exam).where(Exam.group_id.in_(mine)).order_by(Exam.created_at.desc(), Exam.id).limit(200)))
    return summaries(db, rows, user_id)


def detail(db: Session, exam: Exam, viewer_id: str, is_agent: bool = False) -> dict:
    """One exam with what this member may do now and which models can be chosen."""
    m = membership(db, exam.group_id, viewer_id)
    group = get_group(db, exam.group_id)
    drafting = ""
    if group.ai_policy == "humans_only":
        drafting = providers.HUMANS_ONLY
    elif providers.builtin_problem():
        drafting = providers.builtin_problem()
    elif not is_agent:
        from agora.modules.agents import api as agents_api

        if not agents_api.ai_opted_in(db, viewer_id):
            drafting = "opt_in"
    return {**summaries(db, [exam], viewer_id)[0], "is_admin": m is not None and m.role == "admin",
            "models": providers.catalogue(db, exam), "ai_drafting": {"available": not drafting, "why_not": drafting}}
