from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.orm import Session

from agora.core.auth import Principal, require_member_human
from agora.core.db import get_db
from agora.core.errors import NotFound
from agora.fieldlimits import CODE, ID
from agora.modules.moderation import api as moderation
from agora.modules.staffaudit import api as staffaudit

from . import access, api, circles, release
from . import service as svc
from .models import NMReport

router = APIRouter(prefix="/nearmiss", tags=["nearmiss"])

Short = Annotated[str, StringConstraints(max_length=svc.MAX_RULE)]


class CircleIn(BaseModel):
    group_id: str = Field(max_length=ID)
    name: str = Field(max_length=120)
    group_ids: list[Annotated[str, StringConstraints(max_length=ID)]] = Field(default_factory=list, max_length=30)


class SeatIn(BaseModel):
    group_id: str = Field(max_length=ID)


class RespondIn(SeatIn):
    accept: bool


class JoinIn(SeatIn):
    code: str = Field(max_length=CODE)


class SettingsIn(SeatIn):
    members_may_share: bool


class TestIn(BaseModel):
    prompt: str = Field(default="", max_length=4000)
    description: str = Field(default="", max_length=1000)
    must_contain: list[Short] = Field(default_factory=list, max_length=svc.MAX_RULES)
    must_not_contain: list[Short] = Field(default_factory=list, max_length=svc.MAX_RULES)
    pattern_absent: list[Short] = Field(default_factory=list, max_length=svc.MAX_RULES)


class AudienceIn(BaseModel):
    kind: str = Field(max_length=CODE)
    group_id: str | None = Field(default=None, max_length=ID)
    circle_id: str | None = Field(default=None, max_length=ID)


class DraftIn(BaseModel):
    group_id: str = Field(max_length=ID)
    title: str = Field(max_length=300)
    asked: str = Field(max_length=4000)
    did_wrong: str = Field(max_length=4000)
    why_mattered: str = Field(default="", max_length=4000)
    severity: str = Field(max_length=CODE)
    environment: str = Field(default="", max_length=300)
    test: TestIn
    audience: AudienceIn
    hide: list[Annotated[str, StringConstraints(max_length=80)]] = Field(default_factory=list, max_length=30)


class ReportIn(DraftIn):
    checklist: dict[Annotated[str, StringConstraints(max_length=CODE)], bool] = Field(max_length=10)
    digest: str = Field(max_length=CODE)


class ResultIn(SeatIn):
    passed: bool


class FlagIn(SeatIn):
    reason: str = Field(max_length=CODE)


Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=100_000)]


@router.get("/config")
def config(p: Principal = Depends(require_member_human)) -> dict:
    return {"k": release.min_teams(), "give_to_get": release.give_to_get(), "checklist": list(svc.CHECKLIST),
            "severities": list(svc.SEVERITIES), "test_schema": svc.SCHEMA,
            "delay_hours": int(release.delay().total_seconds() // 3600)}


@router.get("/settings")
def settings(group_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    admin = access.require_member(db, group_id, p.user_id).role == "admin"
    return {"members_may_share": access.members_may_share(db, group_id), "is_admin": admin,
            "may_share": access.may_share(db, group_id, p.user_id),
            "verified": release.team_verified(db, group_id)}


@router.put("/settings")
def set_settings(body: SettingsIn, p: Principal = Depends(require_member_human),
                 db: Session = Depends(get_db)) -> dict:
    access.set_members_may_share(db, body.group_id, p.user_id, body.members_may_share)
    return {"members_may_share": body.members_may_share}


@router.post("/circles", status_code=201)
def create_circle(body: CircleIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    c = circles.create(db, p.user_id, body.group_id, body.name, body.group_ids)
    return {"id": c.id, "name": c.name, "join_code": c.join_code}


@router.get("/circles")
def list_circles(group_id: str, p: Principal = Depends(require_member_human),
                 db: Session = Depends(get_db)) -> list[dict]:
    return circles.listing(db, p.user_id, group_id)


@router.post("/circles/join")
def join(body: JoinIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    c = circles.join_with_code(db, p.user_id, body.group_id, body.code)
    return {"id": c.id, "name": c.name}


@router.post("/circles/{circle_id}/invites", status_code=201)
def invite(circle_id: str, body: SeatIn, p: Principal = Depends(require_member_human),
           db: Session = Depends(get_db)) -> dict:
    circles.invite(db, p.user_id, circle_id, body.group_id)
    return {"ok": True}


@router.post("/circles/{circle_id}/respond")
def respond(circle_id: str, body: RespondIn, p: Principal = Depends(require_member_human),
            db: Session = Depends(get_db)) -> dict:
    circles.respond(db, p.user_id, circle_id, body.group_id, body.accept)
    return {"ok": True}


@router.post("/circles/{circle_id}/leave")
def leave(circle_id: str, body: SeatIn, p: Principal = Depends(require_member_human),
          db: Session = Depends(get_db)) -> dict:
    circles.leave(db, p.user_id, circle_id, body.group_id)
    return {"ok": True}


@router.post("/circles/{circle_id}/code")
def rotate_code(circle_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return {"join_code": circles.new_code(db, p.user_id, circle_id)}


@router.delete("/circles/{circle_id}/groups/{group_id}", status_code=204)
def remove_group(circle_id: str, group_id: str, p: Principal = Depends(require_member_human),
                 db: Session = Depends(get_db)) -> None:
    circles.remove(db, p.user_id, circle_id, group_id)


@router.delete("/circles/{circle_id}", status_code=204)
def delete_circle(circle_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> None:
    circles.delete_circle(db, p.user_id, circle_id)


@router.post("/preview")
def preview(body: DraftIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    return svc.preview(db, p.user_id, body.group_id, body.model_dump())


@router.post("/reports", status_code=201)
def file(body: ReportIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict:
    r, counts = svc.file_report(db, p.user_id, body.group_id, body.model_dump())
    return {"id": r.id, "redactions": counts, "test": r.test, "audience": r.audience}


@router.get("/reports/mine")
def mine(group_id: str, limit: Limit = 50, offset: Offset = 0, p: Principal = Depends(require_member_human),
         db: Session = Depends(get_db)) -> list[dict]:
    return release.my_reports(db, p.user_id, group_id, limit, offset)


@router.delete("/reports/{report_id}", status_code=204)
def withdraw(report_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> None:
    svc.withdraw(db, p.user_id, report_id)


@router.get("/pools")
def pools(group_id: str, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> list[dict]:
    return release.pools(db, p.user_id, group_id)


@router.get("/tests")
def tests(group_id: str, limit: Limit = 20, offset: Offset = 0, p: Principal = Depends(require_member_human),
          db: Session = Depends(get_db)) -> dict:
    return release.browse(db, p.user_id, group_id, limit, offset)


@router.get("/tests/{test_id}")
def test(test_id: str, group_id: str, p: Principal = Depends(require_member_human),
         db: Session = Depends(get_db)) -> dict:
    return release.get_test(db, p.user_id, group_id, test_id)


@router.post("/tests/{test_id}/results", status_code=201)
def result(test_id: str, body: ResultIn, p: Principal = Depends(require_member_human),
           db: Session = Depends(get_db)) -> dict:
    r = release.report_result(db, p.user_id, body.group_id, test_id, body.passed)
    return {"test_id": r.report_id, "passed": r.passed}


@router.post("/tests/{test_id}/report", status_code=201)
def flag(test_id: str, body: FlagIn, p: Principal = Depends(require_member_human),
         db: Session = Depends(get_db)) -> dict:
    release.get_test(db, p.user_id, body.group_id, test_id)
    if not moderation.allow_action(db, p.user_id, "nearmiss.flag", 10, 86400):
        raise HTTPException(429, "too many reports today")
    moderation.report(db, p.user_id, "other", f"nearmiss:test:{test_id}", body.reason, "near-miss test")
    return {"ok": True}


@router.get("/admin/stats")
def stats(p: Principal = Depends(staffaudit.admin_human), db: Session = Depends(get_db)) -> dict:
    return api.stats(db)


@router.get("/admin/tests/{test_id}")
def staff_read(test_id: str, p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> dict:
    r = _any_report(db, test_id)
    staffaudit.record(db, p, "nearmiss.read_reported_test", (r.filed_by,), ("nearmiss", r.id))
    return {"id": r.id, "test": r.test, "status": r.status}


@router.post("/admin/tests/{test_id}/remove")
def staff_remove(test_id: str, p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> dict:
    r = _any_report(db, test_id)
    staffaudit.record(db, p, "nearmiss.remove_test", (r.filed_by,), ("nearmiss", r.id))
    r.status = "removed"
    db.flush()
    return {"id": r.id, "status": r.status}


def _any_report(db: Session, report_id: str) -> Any:
    r = db.get(NMReport, report_id)
    if r is None:
        raise NotFound("test not found")
    return r
