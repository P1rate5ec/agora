"""Forgetful Referee control plane: propose, agree the exact questions, submit secrets, run once, deliver, erase."""
from __future__ import annotations

import hashlib
import inspect
import logging
import os
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.crypto import KeyDestroyed, KeyServiceError
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.groups import membership
from agora.core.ids import utcnow
from agora.core.models import Group, GroupMember, User

from . import keys
from .erasure import (
    OPEN,
    answered,
    audit,
    close,
    deadline,
    erase,
    expire,
    is_overdue,
    iso,
    lock,
    secrets_of,
    tell,
)
from .models import RefereeSecret, RefereeSession
from .parties import acting_side, actors, check_party, reachable_actors, still_in_touch, viewing_side
from .runner import MAX_SECRET_CHARS, availability, get_runner, validate_output
from .screening import screen_questions
from .view import audit_view, list_for, to_dict

log = logging.getLogger("agora.referee")
__all__ = ["MAX_SECRET_CHARS", "acting_side", "actors", "audit", "audit_view", "check_party", "erase", "iso", "list_for", "to_dict",
           "viewing_side"]


def cooldown_days() -> int:
    return int(os.environ.get("AGORA_REFEREE_COOLDOWN_DAYS", "14"))


def require_human_user(db: Session, user_id: str) -> None:
    u = db.get(User, user_id)
    if u is None or u.is_agent:
        raise Forbidden("AI agents cannot do this; a human must approve")


def get_session(db: Session, session_id: str) -> RefereeSession:
    s = db.get(RefereeSession, session_id)
    if s is None:
        raise NotFound("this check was not found")
    if s.status in OPEN and is_overdue(s):
        locked = lock(db, session_id)
        if locked is not None and locked.status in OPEN and is_overdue(locked):
            expire(db, locked)
    return s


def _open_session(db: Session, session_id: str, user_id: str) -> tuple[RefereeSession, str]:
    """(locked session, the caller's side) for anything that changes a session."""
    require_human_user(db, user_id)
    s = lock(db, session_id)
    if s is None:
        raise NotFound("this check was not found")
    side = acting_side(db, s, user_id)
    if s.status in OPEN and is_overdue(s):
        raise Conflict("this check ran out of time")
    return s, side


def _too_many(detail: str) -> HTTPException:
    return HTTPException(status_code=429, detail=detail)


def _screen_or_400(texts: list[str]) -> list[dict]:
    questions, problems = screen_questions(texts)
    if problems:
        raise HTTPException(status_code=400, detail={"error": "questions rejected",
                                                     "problems": {str(k): v for k, v in problems.items()}})
    return questions


def _check_available() -> None:
    a = availability()
    if not a["available"]:
        raise HTTPException(status_code=503, detail=a["text"])


def _pairs(left: set[str], right: str) -> object:
    return or_(and_(RefereeSession.a_id.in_(left), RefereeSession.b_id == right),
               and_(RefereeSession.b_id.in_(left), RefereeSession.a_id == right))


def _check_cooldown(db: Session, proposer_id: str, a_id: str, b_id: str) -> None:
    """The asking side is the party, the person asking and every group they run: changing hats does not reset it."""
    admin_of = db.execute(select(GroupMember.group_id).where(
        GroupMember.user_id == proposer_id, GroupMember.role == "admin", GroupMember.left_at.is_(None))).scalars()
    ours = {a_id, proposer_id, *admin_of} - {b_id}
    since = utcnow() - timedelta(days=cooldown_days())
    if db.execute(select(RefereeSession.id).where(
            RefereeSession.status == "done", RefereeSession.origin == "direct", RefereeSession.ran_at >= since,
            _pairs(ours, b_id)).limit(1)).first():
        raise _too_many(f"these two sides had a check in the last {cooldown_days()} days; wait before asking again")


# ---- lifecycle ------------------------------------------------------------------------------------------
def propose(db: Session, proposer_id: str, a_kind: str, a_id: str, b_kind: str, b_id: str, questions: list[str],
            purpose: str = "") -> RefereeSession:
    from agora.modules.moderation import api as mod_api

    require_human_user(db, proposer_id)
    check_party(db, a_kind, a_id)
    if a_kind == "group" and membership(db, a_id, proposer_id) is None:
        raise NotFound("party not found")
    if proposer_id not in actors(db, a_kind, a_id):
        raise Forbidden("you can only propose for yourself or a group you administer")
    if a_kind == "group" and db.get(Group, a_id).status != "open":  # type: ignore[union-attr]
        raise Conflict("this group is archived")
    if a_id == b_id or proposer_id in actors(db, b_kind, b_id):
        raise BadRequest("the two parties must be different and you cannot act for both")
    if not mod_api.allow_action(db, proposer_id, "referee.propose", 10, 86400):
        raise _too_many("too many referee proposals today")
    people = reachable_actors(db, proposer_id, b_kind, b_id)
    _check_available()
    purpose = " ".join(purpose.split())[:1000]
    if purpose and (not mod_api.check_text(purpose)[0] or any(ord(c) < 32 for c in purpose)):
        raise BadRequest("this purpose cannot be sent; please reword it")
    qs = _screen_or_400(questions)
    _check_cooldown(db, proposer_id, a_id, b_id)
    _lock_parties(db, (a_kind, a_id), (b_kind, b_id))
    if db.execute(select(RefereeSession.id).where(RefereeSession.status.in_(OPEN), RefereeSession.origin == "direct",
                                                  _pairs({a_id}, b_id)).limit(1)).first():
        raise Conflict("these two already have an open check; finish or cancel it first")
    s = RefereeSession(a_kind=a_kind, a_id=a_id, b_kind=b_kind, b_id=b_id, proposed_by=proposer_id, purpose=purpose,
                       questions=qs, approvals={"a": proposer_id}, expires_at=deadline("proposed"))
    db.add(s)
    db.flush()
    audit(db, s.id, proposer_id, "proposed", {"version": 1, "questions": len(qs)})
    from agora.core.notify import notify

    for u in people:
        notify(db, u, "referee.proposed", "Someone proposes a Forgetful Referee check", "", {"session_id": s.id})
    events.publish(db, "referee.proposed", {"session_id": s.id})
    return s


def _lock_parties(db: Session, *parties: tuple[str, str]) -> None:
    """Take turns per pair, so two proposals sent at the same moment cannot both become open."""
    for kind, pid in sorted(parties):
        model = User if kind == "user" else Group
        db.execute(select(model.id).where(model.id == pid).with_for_update())


def edit_questions(db: Session, session_id: str, user_id: str, questions: list[str]) -> RefereeSession:
    from agora.modules.moderation import api as mod_api

    s, side = _open_session(db, session_id, user_id)
    if s.status not in OPEN or secrets_of(db, s):
        raise Conflict("questions can only change before any secret is submitted")
    if not still_in_touch(db, s):
        raise Conflict("this check cannot continue")
    if not mod_api.allow_action(db, user_id, "referee.edit", 30, 86400):
        raise _too_many("too many changes today")
    qs = _screen_or_400(questions)
    if s.status == "approved" and not keys.destroy_session_key(s):
        raise HTTPException(status_code=503, detail="the key service is not answering; try again in a moment")
    s.questions = qs
    s.version += 1
    s.approvals = {side: user_id}  # any edit resets approvals; the editor approves their own version
    s.status = "proposed"
    s.key_ref = None  # a session that was agreed had a key; it never held anything and is gone now
    s.key_destroyed_at = None
    s.expires_at = deadline("proposed")
    audit(db, s.id, user_id, "edited", {"version": s.version})
    tell(db, s, "referee.edited", "The questions for a Forgetful Referee check changed; please review them",
         sides=("b" if side == "a" else "a",))
    db.flush()
    return s


def approve(db: Session, session_id: str, user_id: str, version: int) -> RefereeSession:
    s, side = _open_session(db, session_id, user_id)
    if s.status != "proposed":
        raise Conflict(f"session is {s.status}")
    if version != s.version:
        raise Conflict("the question list changed; review the current version")
    if side in (s.approvals or {}):
        return s
    if not still_in_touch(db, s):
        raise Conflict("this check cannot continue")
    _check_available()
    _screen_or_400([q["text"] for q in s.questions])  # rules may have become stricter since it was proposed
    _check_cooldown(db, s.proposed_by, s.a_id, s.b_id)
    s.approvals = {**(s.approvals or {}), side: user_id}
    audit(db, s.id, user_id, "approved", {"version": s.version, "side": side})
    if {"a", "b"} <= set(s.approvals):
        s.status = "approved"
        s.expires_at = deadline("approved")
        try:
            keys.new_session_key(s)
        except KeyServiceError as exc:
            raise HTTPException(status_code=503, detail="the key service is not answering; try again in a moment") from exc
        audit(db, s.id, "system", "agreed", {"version": s.version})
        tell(db, s, "referee.agreed", "Both sides agreed the referee's questions; it is time to add your text",
             skip=(user_id,))
    db.flush()
    return s


def check_content(content: str) -> str:
    limit = availability()["max_secret_chars"]
    if not content or not content.strip():
        raise BadRequest("the text is empty")
    if len(content) > limit:
        raise BadRequest(f"the text must be at most {limit:,} characters")
    try:
        content.encode()
    except UnicodeEncodeError as exc:
        raise BadRequest("the text contains characters that cannot be stored") from exc
    return content


def store_secret(db: Session, s: RefereeSession, side: str, user_id: str, content: str) -> RefereeSecret:
    raw = check_content(content).encode()
    sha = hashlib.sha256(raw).hexdigest()
    ct, nonce, wrapped = keys.encrypt(s, side, raw)
    sec = RefereeSecret(session_id=s.id, side=side, submitted_by=user_id, sha256=sha,
                        seal_id=_seal_hash(db, s, side, user_id, sha), ciphertext=ct, nonce=nonce, wrapped_dek=wrapped)
    db.add(sec)
    db.flush()
    return sec


def _seal_hash(db: Session, s: RefereeSession, side: str, user_id: str, sha: str) -> str | None:
    """A time-stamp for the submitter's own hash. Optional: without the seal module the check still works."""
    try:
        from agora.modules.seal import api as seal_api

        with db.begin_nested():
            return str(seal_api.seal_hash(db, user_id, sha, "referee.secret", {"session_id": s.id, "side": side})["seal_id"])
    except Exception as exc:  # noqa: BLE001 - module off, missing or failing
        log.warning("referee secret hash was not sealed (%s)", type(exc).__name__)
        return None


def submit_secret(db: Session, session_id: str, user_id: str, content: str) -> RefereeSession:
    s, side = _open_session(db, session_id, user_id)
    if s.status != "approved":
        raise Conflict(f"session is {s.status}")
    if any(x.side == side for x in secrets_of(db, s)):
        raise Conflict("your side already submitted")
    if not still_in_touch(db, s):
        raise Conflict("this check cannot continue")
    _check_available()
    try:
        store_secret(db, s, side, user_id, content)
    except KeyDestroyed:  # the key is gone, so nothing can ever be read: end it instead of staying stuck
        close(db, s, "system", "key_lost")
        return s
    except KeyServiceError as exc:
        raise HTTPException(status_code=503, detail="the key service is not answering; try again in a moment") from exc
    audit(db, s.id, user_id, "secret_submitted", {"side": side})
    if {x.side for x in secrets_of(db, s)} == {"a", "b"}:
        run(db, s)
    else:
        tell(db, s, "referee.waiting", "The referee is waiting for your side's text",
             sides=("b" if side == "a" else "a",))
    db.flush()
    return s


def _run_params(runner: object) -> set[str]:
    try:
        return set(inspect.signature(runner.run).parameters)  # type: ignore[attr-defined]
    except (TypeError, ValueError, AttributeError):
        return set()


def run(db: Session, s: RefereeSession) -> RefereeSession:
    """One run per approved session: decrypt, ask the sealed runner, validate strictly, deliver, erase."""
    if s.status != "approved" or s.ran_at is not None:
        raise Conflict("this session already ran or is not approved")
    refuse_if_paused(db, "execution")  # before anything runs or is erased: the caller's transaction rolls back
    secrets = {x.side: x for x in secrets_of(db, s)}
    ids = [q["id"] for q in s.questions]
    runner = get_runner()
    params = _run_params(runner)
    if "db" in params:  # LLM runner: the gateway's "agents" switch, checked before anything is consumed or erased
        from agora.modules.agents import gateway

        gateway.require_not_paused(db)
    # with a session the LLM gateway also applies the system budget, rate limit and kill switch;
    # Ground runners take `session` (the Ground's "execution" switch check reuses this transaction)
    extra = {"db": db} if "db" in params else {"session": db} if "session" in params else {}
    s.ran_at = utcnow()
    try:
        a, b = keys.decrypt(s, secrets["a"]), keys.decrypt(s, secrets["b"])
        result = runner.run(s.questions, a, b, **extra)
        answers = validate_output(result.raw, ids)
        s.attested = result.attested
        s.runner = result.runner[:32]
    except HTTPException:  # paused, over budget, not set up: nothing was answered, so nothing is used up or erased
        raise
    except Exception as exc:  # noqa: BLE001 - a runner failure must still erase
        log.warning("referee run failed (%s)", type(exc).__name__)
        answers, s.runner = None, str(getattr(runner, "name", "unknown"))[:32]
    s.output_valid = answers is not None
    s.answers = answers or {qid: "cannot_say" for qid in ids}
    s.status = "done"
    audit(db, s.id, "system", "ran", {"runner": s.runner, "valid": s.output_valid})
    erase(db, s, "after_run")
    answered(db, s)  # delivered to both sides in the same transaction
    db.flush()
    return s


def refuse_if_paused(db: Session, name: str) -> None:
    """Operator kill switch (tripwire module, built in parallel; missing module = switch off)."""
    try:
        from agora.modules.tripwire import api as tw
    except ImportError:
        return
    if tw.switch_on(db, name):
        raise HTTPException(status_code=503, detail="paused by operator")


def cancel(db: Session, session_id: str, user_id: str) -> RefereeSession:
    require_human_user(db, user_id)
    s = lock(db, session_id)
    if s is None:
        raise NotFound("this check was not found")
    acting_side(db, s, user_id)
    if s.status not in OPEN:
        raise Conflict(f"session is {s.status}")
    close(db, s, user_id, "cancelled")
    return s
