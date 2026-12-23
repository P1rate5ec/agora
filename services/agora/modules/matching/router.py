"""HTTP routes, mounted under /v1/matching."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_human
from agora.core.db import get_db

from . import answers, colleagues, collision, recognition, service

router = APIRouter(prefix="/matching", tags=["matching"])

DB = Annotated[Session, Depends(get_db)]
Human = Annotated[Principal, Depends(require_human)]
Anyone = Annotated[Principal, Depends(get_principal)]


@router.get("/suggestions")
def get_suggestions(
    p: Anyone, db: DB, limit: Annotated[int, Query(ge=1, le=50)] = 10
) -> dict:
    return {"items": service.suggestions(db, p.user_id, limit=limit)}


@router.get("/colleagues")
def get_colleagues(p: Anyone, db: DB, limit: Annotated[int, Query(ge=1, le=50)] = 10) -> dict:
    """People the member already publishes with (network ranker only; otherwise empty). See colleagues.py."""
    return {"items": colleagues.cards(db, p.user_id, limit=limit)}


@router.get("/answers")
def get_answers(p: Anyone, db: DB) -> dict:
    """The member's own answers to the matching questions (answers.py); `{enabled: false}` when switched off."""
    return answers.view(db, p.user_id)


@router.put("/answers")
def put_answers(body: answers.MatchAnswersIn, p: Human, db: DB) -> dict:
    return answers.save(db, p.user_id, body)


@router.get("/recognition")
def get_recognition(p: Anyone, db: DB) -> dict:
    """The member's own choice: may co-authors recognise them (recognition.py); `{enabled: false}` when not offered."""
    return recognition.view(db, p.user_id)


@router.put("/recognition")
def put_recognition(body: recognition.CoauthorRecognitionIn, p: Human, db: DB) -> dict:
    return recognition.save(db, p.user_id, body.recognised)


@router.post("/suggestions/{user_id}/save")
def save_suggestion(user_id: str, p: Human, db: DB) -> dict:
    service.save(db, p.user_id, user_id)
    return {"ok": True}


@router.post("/suggestions/{user_id}/skip")
def skip_suggestion(user_id: str, p: Human, db: DB) -> dict:
    service.skip(db, p.user_id, user_id)
    return {"ok": True}


@router.delete("/suggestions/{user_id}/save")
def unsave_suggestion(user_id: str, p: Human, db: DB) -> dict:
    """Undo save. Always `{ok: true, saved: false}` (idempotent)."""
    service.unsave(db, p.user_id, user_id)
    return {"ok": True, "saved": False}


@router.delete("/suggestions/{user_id}/skip")
def unskip_suggestion(user_id: str, p: Human, db: DB) -> dict:
    """Undo skip. Always `{ok: true, skipped: false}` (idempotent; the other person is never told)."""
    service.unskip(db, p.user_id, user_id)
    return {"ok": True, "skipped": False}


@router.get("/saved")
def get_saved(p: Anyone, db: DB) -> dict:
    return {"items": service.saved_list(db, p.user_id)}


@router.post("/collision/opt-in")
def collision_opt_in(p: Human, db: DB) -> dict:
    return collision.set_opt_in(db, p.user_id, True)


@router.post("/collision/opt-out")
def collision_opt_out(p: Human, db: DB) -> dict:
    return collision.set_opt_in(db, p.user_id, False)


@router.get("/collision/current")
def collision_current(p: Anyone, db: DB) -> dict:
    return collision.current(db, p.user_id)
