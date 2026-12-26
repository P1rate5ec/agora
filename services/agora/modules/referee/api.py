"""Functions other modules may call (escrow, Look Then Pay, If We Vanish, ...). See README.md.

Errors are agora.core.errors HTTP exceptions (404 / 403 / 409 / 400; 400 detail lists rejected questions).
"""
from __future__ import annotations

import contextlib

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.crypto import KeyServiceError, get_key_service
from agora.core.errors import BadRequest, Conflict

from . import erasure, keys, parties, service
from .models import RefereeSession
from .screening import screen_questions


def screen(questions: list[str]) -> dict:
    """Dry-run the question screen: {"ok": bool, "questions": [...], "problems": {index: [reasons]}}."""
    qs, problems = screen_questions(questions)
    return {"ok": not problems, "questions": qs, "problems": {str(k): v for k, v in problems.items()}}


def run_check(db: Session, party_a: dict, party_b: dict, questions: list[str], secret_a: str, secret_b: str,
              requested_by: str, origin: str, origin_ref: str | None = None) -> dict:
    """Run one referee check immediately, for a module that already holds both parties' agreement to the exact
    questions (for example an escrow Deal Card whose check terms both signed). party = {"kind": "user"|"group",
    "id"}. Questions are still screened; secrets are encrypted for the session, sealed by hash, given to the
    SealedRunner once, then erased. One check per (origin, origin_ref). Returns
    {"session_id", "answers": {q1: "yes"|"no"|"cannot_say"}, "questions", "output_valid", "attested",
     "erasure_seal_id", "secret_seals": {"a", "b"}}.
    The answer is a strong hint, not proof: a side can plant instructions in its material."""
    if not origin or origin == "direct" or len(origin) > 32 or len(origin_ref or "") > 64:
        raise BadRequest("origin must name the calling module")
    for p in (party_a, party_b):
        parties.check_party(db, p.get("kind", ""), p.get("id", ""))
    if origin_ref and _already_ran(db, origin, origin_ref):
        raise Conflict("this check already ran")
    qs = service._screen_or_400(questions)
    service._check_available()
    for text in (secret_a, secret_b):
        service.check_content(text)
    service.refuse_if_paused(db, "execution")
    s = RefereeSession(a_kind=party_a["kind"], a_id=party_a["id"], b_kind=party_b["kind"], b_id=party_b["id"],
                       proposed_by=requested_by, origin=origin, origin_ref=origin_ref, questions=qs,
                       approvals={"a": f"via:{origin}", "b": f"via:{origin}"}, status="approved",
                       expires_at=erasure.deadline("approved"))
    try:
        with db.begin_nested():
            db.add(s)
            db.flush()
    except IntegrityError as exc:  # another request for the same thing won the race
        raise Conflict("this check already ran") from exc
    keys.new_session_key(s)
    key_ref = s.key_ref
    try:
        erasure.audit(db, s.id, requested_by, "check_requested", {"origin": origin})
        sa = service.store_secret(db, s, "a", requested_by, secret_a)
        sb = service.store_secret(db, s, "b", requested_by, secret_b)
        service.run(db, s)
    except Exception:
        _drop_key(key_ref)  # the caller's transaction rolls back; never leave a key behind for it
        raise
    return {"session_id": s.id, "answers": s.answers, "questions": s.questions, "output_valid": s.output_valid,
            "attested": s.attested, "erasure_seal_id": s.erasure_seal_id,
            "secret_seals": {"a": sa.seal_id, "b": sb.seal_id}}


def _already_ran(db: Session, origin: str, origin_ref: str) -> bool:
    return db.execute(select(RefereeSession.id).where(
        RefereeSession.origin == origin, RefereeSession.origin_ref == origin_ref)).first() is not None


def _drop_key(key_ref: str | None) -> None:
    if key_ref:
        with contextlib.suppress(KeyServiceError):
            get_key_service().destroy(key_ref)


def propose_session(db: Session, proposer_id: str, party_a: dict, party_b: dict, questions: list[str],
                    purpose: str = "") -> dict:
    """Start the two-sided flow (both must approve the exact list, then each submits its secret)."""
    s = service.propose(db, proposer_id, party_a["kind"], party_a["id"], party_b["kind"], party_b["id"],
                        questions, purpose)
    return service.to_dict(db, s, "a")


def get_result(db: Session, session_id: str) -> dict:
    """Status/answers without secrets (answers only once done)."""
    return service.to_dict(db, service.get_session(db, session_id), None)


def destroy_pending_keys(db: Session) -> int:
    """Job: retry key destruction for erased sessions whose key service call failed."""
    return keys.destroy_pending_keys(db)


def expire_due(db: Session) -> int:
    """Job: close and erase every open session past its time limit."""
    return erasure.expire_due(db)


def export_user_data(db: Session, user_id: str) -> dict:
    return erasure.export_user(db, user_id)


def delete_user_data(db: Session, user_id: str) -> None:
    erasure.delete_user(db, user_id)


PERIODIC_JOBS = [("referee.destroy_pending_keys", destroy_pending_keys, 900), ("referee.expire_due", expire_due, 900)]

__all__ = ["delete_user_data", "destroy_pending_keys", "expire_due", "export_user_data", "get_result",
           "propose_session", "run_check", "screen"]
