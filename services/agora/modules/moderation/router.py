from __future__ import annotations

import os
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, get_principal_allow_banned
from agora.core.db import get_db
from agora.core.meetings import web_url
from agora.modules.staffaudit import api as staffaudit

from . import content, desk, freeze, imagescan, parts, safety_routes, service, staff_actions, staff_routes
from .models import Appeal, AuditLog, ModAction, Report

router = APIRouter(prefix="/moderation", tags=["moderation"], lifespan=imagescan.at_start)

def minimum_age() -> int:
    """The minimum age to join, stated only in the policy, Terms and Privacy, never advertised. Adults only for now
    (the founder 2026-12-12): the account module's setting (AGORA_MIN_AGE) when it has one, else 18."""
    try:
        from agora.modules.account.agegate import min_age  # type: ignore[attr-defined]
    except ImportError:
        return 18
    return int(min_age())


POLICY = {
    "summary": [
        "Agora is for people doing research and study together.",
        "Be respectful: no harassment, hate, threats, sexual content involving minors, or impersonation.",
        "No spam, scams, repeated links, or harvesting of other people's contact details.",
        "AI agents are always labelled and act only with a human's approval.",
        "You can block anyone, and report any member and anything they write, from its menu.",
        "Moderators review reports; actions can be appealed once per action.",
    ],
    "report_response": "Reports are reviewed by people; urgent threats to safety should go to local emergency services.",
}


class ReportIn(BaseModel):
    # content: anything a feature lists in its reportable.py; target_id is "<module>:<key>:<row id>" (content.py)
    kind: Literal["user", "chat_message", "feed_status", "profile", "group", "agent", "question", "question_post", "content", "other"]
    target_id: str = Field(min_length=1, max_length=128)
    reason: Literal["spam", "harassment", "hate", "sexual", "violence", "self_harm", "impersonation", "scam", "minor", "other"]
    details: str = Field(default="", max_length=2000)
    evidence_ids: list[str] = Field(default_factory=list, max_length=10)
    target_user_id: str | None = Field(default=None, max_length=64)


class ResolveIn(BaseModel):
    action: Literal["dismiss", "warn", "remove_content", "suspend", "ban"]
    note: str = Field(default="", max_length=2000)
    # Only for a report the server could not bind to an account (chat message, group, other): the moderator names the
    # author after checking the content. Recorded as target_set_by; refused when the report already has a target.
    target_user_id: str | None = Field(default=None, max_length=64)
    # remove_content on a serious report keeps an encrypted copy first; true = remove it even when that copy fails.
    without_copy: bool = False


class PartIn(BaseModel):
    target_id: str = Field(min_length=1, max_length=128)  # one of the `parts` of GET /queue/{id}/content


class AppealIn(BaseModel):
    text: str = Field(default="", max_length=4000)


class DecideIn(BaseModel):
    overturn: bool
    note: str = Field(default="", max_length=2000)


def _rep(r: Report, staff: bool = True) -> dict:
    out = {"id": r.id, "kind": r.target_kind, "target_id": r.target_id, "reason": r.reason, "status": r.status,
           "created_at": r.created_at, "resolution": r.resolution}
    if staff:
        out.update(reporter_id=r.reporter_id, source=r.source, target_user_id=r.target_user_id, details=r.details,
                   claimed_user_id=r.claimed_user_id, target_set_by=r.target_set_by, proposed_action=r.proposed_action,
                   proposed_by=r.proposed_by,
                   evidence_ids=r.evidence_ids, assigned_to=r.assigned_to, resolution_note=r.resolution_note, resolved_by=r.resolved_by)
    return out


def _masked(row: dict) -> dict:
    """Unsigned content keeps its author's account to itself, for staff too."""
    return {**row, "target_user_id": None} if row.get("author_hidden") else row


def _one(db: Session, r: Report) -> dict:
    return _masked({**_rep(r), **desk.enrich(db, [r])[0]})


def _appeal(a: Appeal) -> dict:
    return {"id": a.id, "action_id": a.action_id, "user_id": a.user_id, "text": a.text, "status": a.status, "decision_note": a.decision_note}


def _staff_appeal(db: Session, a: Appeal, viewer_id: str) -> dict:
    """What somebody needs to decide it: what was done, about what, why, and whether the viewer may be the one to decide."""
    act = db.get(ModAction, a.action_id)
    rep = db.get(Report, act.report_id) if act is not None and act.report_id else None
    hidden = rep is not None and content.hides_author(db, rep)
    row = {**_appeal(a), "created_at": a.created_at, "action": act.kind if act else "", "action_note": act.reason if act else "",
           "acted_at": act.created_at if act else None, "reason": rep.reason if rep else "other", "report_id": rep.id if rep else None,
           "label": content.label(rep.target_kind, rep.target_id) if rep else "", "author_hidden": hidden,
           "needs_other": bool(act and viewer_id in (act.actor_id, act.user_id, rep.proposed_by if rep else None))}
    return {**row, "user_id": None} if hidden else row


def safety_contact() -> str:
    """AGORA_SAFETY_CONTACT_EMAIL: an address people outside the app can write to about safety. Empty when it is not set
    (or not one plain address): clients then point to the in-app contact page, never to an address nobody reads."""
    value = os.environ.get("AGORA_SAFETY_CONTACT_EMAIL", "").strip()
    return value if re.fullmatch(r"[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+", value) else ""


@router.get("/policy")
def policy() -> dict:
    """`contact_email` is "" when no safety address is set; `contact_page` always works (a page of the web app)."""
    return {"minimum_age": minimum_age(), **POLICY, "contact_email": safety_contact(), "contact_page": f"{web_url()}/contact"}


@router.post("/blocks/{user_id}", status_code=201)
def block(user_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    if not service.allow_action(db, p.user_id, "block", 100, 3600):
        raise HTTPException(429, "too many blocks, try again later")
    row = service.block(db, p.user_id, user_id)
    return {"blocked_id": row.blocked_id, "created_at": row.created_at}


@router.delete("/blocks/{user_id}")
def unblock(user_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return {"removed": service.unblock(db, p.user_id, user_id)}


@router.get("/blocks")
def list_blocks(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    rows = service.blocks_by(db, p.user_id)
    names = safety_routes._names(db, [b.blocked_id for b in rows])
    return [{"blocked_id": b.blocked_id, "display_name": names.get(b.blocked_id, "Member"), "created_at": b.created_at} for b in rows]


@router.post("/reports", status_code=201)
def create_report(body: ReportIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    if not service.allow_action(db, p.user_id, "report", 20, 3600):
        raise HTTPException(429, "too many reports, try again later")
    rep = service.create_report(db, p.user_id, body.kind, body.target_id, body.reason, body.details, body.evidence_ids, body.target_user_id)
    return _rep(rep, staff=False)


@router.get("/queue")
def get_queue(status: str | None = "open", limit: int = 50, offset: int = 0,
              p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> list[dict]:
    """Urgent first, then the longest waiting. `target_user_id` is empty and `author_hidden` true for something written
    without a name: decisions still reach its author."""
    rows = service.queue(db, status, limit, offset)
    out = [_masked({**_rep(r), **more}) for r, more in zip(rows, desk.enrich(db, rows), strict=True)]
    return staffaudit.audited(db, p, "moderation.queue_view", out, ("moderation_queue", status or "all"))


@router.get("/queue/{report_id}/content")
def reported_content(report_id: str, p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> dict:
    """The reported words and, under them, the parts others wrote in it (parts.py), opened on request. Every opening is in
    the staff log and in the "who looked at my data" of everyone whose words were shown."""
    rep = service._report(db, report_id)
    out = {**content.view(db, rep), "parts": parts.of(db, rep)}
    staffaudit.record(db, p, "moderation.read_reported", [rep.target_user_id, *dict.fromkeys(x["author_id"] for x in out["parts"])], ("report", report_id))
    return out


@router.post("/queue/{report_id}/part")
def point_at_part(report_id: str, body: PartIn, p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> dict:
    """The report is about one part of what was reported: decisions then reach the person who wrote that part."""
    rep = parts.point_at(db, report_id, p.user_id, body.target_id)
    return staffaudit.audited(db, p, "moderation.point_at_part", _one(db, rep), ("report", report_id), subject_ids=[rep.target_user_id])


@router.post("/queue/{report_id}/assign")
def assign(report_id: str, p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> dict:
    return staffaudit.audited(db, p, "moderation.assign", _one(db, service.assign(db, report_id, p.user_id)), ("report", report_id))


@router.post("/queue/{report_id}/resolve")
def resolve(report_id: str, body: ResolveIn, p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> dict:
    rep = service.resolve(db, report_id, p.user_id, body.action, body.note, p.is_admin, body.target_user_id, body.without_copy)
    return staffaudit.audited(db, p, "moderation.resolve", _one(db, rep), ("report", report_id), subject_ids=[rep.target_user_id])


@router.get("/audit")
def audit(limit: int = 100, offset: int = 0, p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> list[dict]:
    def row(a: AuditLog) -> dict:
        rep = db.get(Report, a.subject_id) if a.subject_type == "report" else None
        detail = a.detail
        if isinstance(detail, dict) and ("before" in detail or (rep is not None and content.hides_author(db, rep))):
            detail = {k: v for k, v in detail.items() if k not in ("target_user_id", "before")}  # written without a name
        return {"id": a.id, "actor_id": a.actor_id, "action": a.action, "subject_type": a.subject_type,
                "subject_id": a.subject_id, "detail": detail, "created_at": a.created_at}
    return staffaudit.audited(db, p, "moderation.audit_view", [row(a) for a in service.audit_log(db, limit, offset)],
                              ("moderation_audit", None))


@router.post("/users/{user_id}/unban")
def unban(user_id: str, p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> dict:
    """Two staff members (staff_actions.py): the first call proposes, a different staff member's call lifts it."""
    out = staff_actions.act(db, p.user_id, p.is_admin, user_id, "unban")
    if out["state"] == "proposed":
        staffaudit.record(db, p, "moderation.unban_proposed", [user_id], ("user", user_id))
        return {"user_id": user_id, "status": "awaiting_second", "report_id": out["report_id"]}
    staffaudit.record(db, p, "moderation.unban", [user_id], ("user", user_id))
    return {"user_id": user_id, "status": "active", "report_id": out["report_id"]}


@router.get("/me/actions")
def my_actions(p: Principal = Depends(get_principal_allow_banned), db: Session = Depends(get_db)) -> list[dict]:
    freeze.expire_due(db, user_id=p.user_id)  # a freeze whose time is up ends here even if the job is late
    # keeps the original keys; adds reason_category, content {kind, target_id} | None, appeal {id, status, decision_note} | None
    return [safety_routes.action_detail(db, a) for a in service.actions_for(db, p.user_id)]


@router.post("/actions/{action_id}/appeal", status_code=201)
def appeal(action_id: str, body: AppealIn, p: Principal = Depends(get_principal_allow_banned), db: Session = Depends(get_db)) -> dict:
    return _appeal(service.file_appeal(db, p.user_id, action_id, body.text))


@router.get("/appeals")
def appeals(p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> list[dict]:
    return staffaudit.audited(db, p, "moderation.appeals_view", [_staff_appeal(db, a, p.user_id) for a in service.open_appeals(db)], ("appeals", None))


@router.post("/appeals/{appeal_id}/decide")
def decide(appeal_id: str, body: DecideIn, p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> dict:
    return staffaudit.audited(db, p, "moderation.appeal_decide",
                              _appeal(service.decide_appeal(db, appeal_id, p.user_id, body.overturn, body.note, p.is_admin)), ("appeal", appeal_id))


router.include_router(safety_routes.router)  # mutes, restricts, muted words, contact prefs, my reports
router.include_router(staff_routes.router)  # emergency freeze, kept evidence
