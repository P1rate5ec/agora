"""HTTP routes, mounted under /v1/matching."""
from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_human
from agora.core.db import get_db

from . import answers, colleagues, collision, emptystate, newfit, overlap, recognition, service

router = APIRouter(prefix="/matching", tags=["matching"])

DB = Annotated[Session, Depends(get_db)]
Human = Annotated[Principal, Depends(require_human)]
Anyone = Annotated[Principal, Depends(get_principal)]


@router.get("/suggestions")
def get_suggestions(
    p: Anyone, db: DB, limit: Annotated[int, Query(ge=1, le=50)] = 10
) -> dict:
    items = service.suggestions(db, p.user_id, limit=limit)
    newfit.seen(db, p.user_id)  # no news about people who could be seen here (only when the member wants the notice)
    return {"items": items}


@router.get("/empty-state")
def get_empty_state(p: Human, db: DB, lang: Literal["en", "fr"] = "en") -> dict:
    """Why the member's list is empty and what they can do next, in words both apps show (emptystate.py)."""
    return emptystate.describe(db, p.user_id, lang)


@router.get("/new-fit")
def get_new_fit(p: Anyone, db: DB) -> dict:
    """The member's own choice: tell them when new people fit (newfit.py); `{enabled: false}` when not offered."""
    return newfit.view(db, p.user_id)


@router.put("/new-fit")
def put_new_fit(body: newfit.NewFitIn, p: Human, db: DB) -> dict:
    return newfit.save(db, p.user_id, body.wanted)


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


@router.get("/overlap")
def get_overlap(p: Anyone, db: DB) -> dict:
    """The member's own choice: may match cards name what they and the reader both list (overlap.py)."""
    return overlap.view(db, p.user_id)


@router.put("/overlap")
def put_overlap(body: overlap.OverlapIn, p: Human, db: DB) -> dict:
    return overlap.save(db, p.user_id, body.shown)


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


@router.delete("/skips")
def unskip_everyone(p: Human, db: DB) -> dict:
    """Undo every skip that still counts. `restored`: how many people the member had skipped (their own count; not all
    of them can necessarily be suggested again, and nobody is told)."""
    return {"ok": True, "restored": service.unskip_all(db, p.user_id)}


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
