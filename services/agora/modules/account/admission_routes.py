"""Routes about joining: the public admission state, the Terms record, and the staff view (admission.py, terms.py)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, require_human
from agora.core.db import get_db
from agora.modules.staffaudit import api as staffaudit

from . import admission, terms


class AcceptTermsIn(BaseModel):
    version: str = Field(min_length=1, max_length=80)


def limited(request: Request, user_id: str) -> bool:
    """True when this account or network tried too many invite codes in the last minute."""
    try:
        from agora.modules.waitlist.api import allow_invite_try
    except ImportError:
        return False
    return not allow_invite_try(request.app.state, request.client.host if request.client else None, user_id)


def register(router: APIRouter) -> None:
    @router.get("/admission")
    def admission_state(db: Session = Depends(get_db)) -> dict[str, Any]:
        """Public: can someone new join now? One word, no numbers."""
        return {"state": admission.state(db)}

    @router.post("/terms/accept", response_model=None)
    def accept_terms(body: AcceptTermsIn, p: Principal = Depends(require_human),
                     db: Session = Depends(get_db)) -> dict[str, Any] | JSONResponse:
        """A member accepts the current Terms and Privacy policy (asked once per version; nothing is blocked)."""
        try:
            terms.accept(db, p.user_id, body.version)
        except terms.TermsError as exc:
            return JSONResponse({"detail": exc.detail, "code": exc.code}, status_code=409)
        return terms.status(db, p.user_id)

    @router.get("/admin/admission")
    def admission_staff(p: Principal = Depends(staffaudit.staff_human), db: Session = Depends(get_db)) -> dict[str, Any]:
        """Mode, member count, limit and what is misconfigured. Counts only."""
        if not p.is_admin:
            raise HTTPException(403, "admin only")
        return {**admission.staff_state(db), "terms_version": terms.CURRENT, "terms_required": terms.required()}
