"""Invite routes. Public: does a code work right now. Staff: human admins only, every call audited (router.py)."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal
from agora.core.db import get_db

from . import invite_limits, invites, wording
from .config import problems, real_email, waitlist_settings
from .invite_jobs import held_because

Status = Literal["invited", "joined", "expired", "waiting", "unsure", "refused", "revoked"]
REASON = Field(min_length=10, max_length=500)


class InviteCodeIn(BaseModel):
    code: str = Field(min_length=1, max_length=400)


class InvitePreviewIn(BaseModel):
    field: str | None = Field(default=None, max_length=32)
    count: int = Field(ge=1, le=invites.MAX_BATCH)


class InviteBatchIn(InvitePreviewIn):
    reason: str = REASON


class InviteOneIn(BaseModel):
    email: str = Field(max_length=320)
    reason: str = REASON


class InviteLinkIn(BaseModel):
    reason: str = REASON


def _admission(db: Session) -> dict[str, Any] | None:
    try:
        from agora.modules.account.api import admission_overview
    except ImportError:
        return None
    return admission_overview(db)


def _field(field: str | None) -> str | None:
    if field and field not in wording.FIELDS:
        raise HTTPException(422, "Choose a field of research.")
    return field or None


def _can_email() -> None:
    if problems():
        raise HTTPException(409, "Invites cannot be e-mailed yet: the sender details or the e-mail relay are not set up.")


def register(router: APIRouter, human_admin: Callable[..., Principal], audit: Callable[..., None]) -> None:
    @router.post("/invites/check")
    def check_invite(body: InviteCodeIn, request: Request, db: Session = Depends(get_db)) -> dict[str, str]:
        """For the invite page, before the person makes an account: ready | invalid | paused | full. Every code that
        does not work is "invalid". Nothing is used up."""
        if not invite_limits.allow_try(request.app.state, request.client.host if request.client else None):
            raise HTTPException(429, "Too many tries. Wait a minute and try again.", headers={"Retry-After": "60"})
        from agora.modules.account.api import admission_state

        state = admission_state(db)
        if state in ("paused", "full"):
            return {"status": state}
        return {"status": "ready" if invites.usable(db, body.code) else "invalid"}

    @router.get("/admin/invites")
    def list_invites(status: Status | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                     p: Principal = Depends(human_admin), db: Session = Depends(get_db)) -> dict[str, Any]:
        """Everything the invite screen shows. Addresses are shortened; codes are never shown."""
        audit(db, p, "waitlist.invites", "invite counts and shortened addresses")
        s = waitlist_settings()
        return {"counts": invites.counts(db), "eligible_by_field": invites.eligible_by_field(db),
                "admission": _admission(db), "problems": problems(s), "email": "real" if real_email(s) else "fake",
                "held": held_because(db, s), "invite_days": max(1, s.invite_days), "max_batch": invites.MAX_BATCH,
                "items": invites.listing(db, status, limit, offset)}

    @router.post("/admin/invites/preview")
    def preview(body: InvitePreviewIn, p: Principal = Depends(human_admin), db: Session = Depends(get_db)) -> dict[str, Any]:
        """How many people a batch would reach. Sends nothing."""
        audit(db, p, "waitlist.invite_preview", "invite preview (counts only)")
        adm = _admission(db)
        return {**invites.preview(db, _field(body.field), body.count), "places_left": adm["places_left"] if adm else None}

    @router.post("/admin/invites/batch", status_code=202)
    def batch(body: InviteBatchIn, p: Principal = Depends(human_admin), db: Session = Depends(get_db)) -> dict[str, int]:
        field = _field(body.field)
        _can_email()
        audit(db, p, "waitlist.invite_batch", body.reason)
        return {"queued": invites.invite_batch(db, field, body.count, p.user_id)}

    @router.post("/admin/invites/one", status_code=202)
    def one(body: InviteOneIn, p: Principal = Depends(human_admin), db: Session = Depends(get_db)) -> dict[str, Any]:
        """Invite one confirmed waitlist address. Anyone else: 404, make a link instead."""
        _can_email()
        out = invites.invite_address(db, body.email, p.user_id)
        audit(db, p, "waitlist.invite_one", body.reason)
        return out

    @router.post("/admin/invites/link", status_code=201)
    def link(body: InviteLinkIn, p: Principal = Depends(human_admin), db: Session = Depends(get_db)) -> dict[str, Any]:
        """A single-use link for staff to hand over. Shown once."""
        audit(db, p, "waitlist.invite_link", body.reason)
        return invites.make_link(db, p.user_id)

    @router.post("/admin/invites/{invite_id}/resend", status_code=202)
    def resend(invite_id: str, p: Principal = Depends(human_admin), db: Session = Depends(get_db)) -> dict[str, Any]:
        _can_email()
        out = invites.resend(db, invite_id)
        audit(db, p, "waitlist.invite_resend", f"invite {invite_id}")
        return out

    @router.post("/admin/invites/{invite_id}/revoke")
    def revoke(invite_id: str, p: Principal = Depends(human_admin), db: Session = Depends(get_db)) -> dict[str, Any]:
        out = invites.revoke(db, invite_id)
        audit(db, p, "waitlist.invite_revoke", f"invite {invite_id}")
        return out
