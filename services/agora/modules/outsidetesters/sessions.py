"""Sealed-room sessions: a time-boxed right to put questions to one version of the system."""
from __future__ import annotations

import hashlib
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow

from . import room
from .common import aware, get_programme, limit
from .hazards import hazard_reasons, refuse_hazards
from .models import Probe, RoomSession
from .service import load_target, require_approved, require_open

SESSION_HOURS = 2
MAX_PROBES = 100
MAX_QUESTION = 8000
WITHHELD = "The answer was held back by the safety screen: it touches a hazardous subject that is out of scope here."


def open_room(db: Session, pid: str, user_id: str) -> RoomSession:
    p = get_programme(db, pid, user_id, lock=True)
    require_approved(db, p, user_id)
    require_open(p)
    st = room.require_room()
    load_target(db, p)
    now = utcnow()
    for s in db.execute(select(RoomSession).where(RoomSession.programme_id == p.id, RoomSession.tester_id == user_id,
                                                  RoomSession.status == "open")).scalars():
        if live(s, now):
            return s
        s.status, s.closed_at = "expired", now
    limit(db, user_id, "session", 20, 86400)
    s = RoomSession(programme_id=p.id, tester_id=user_id, room_ref=p.target_sha256 or "", real=st == "real",
                    expires_at=now + timedelta(hours=SESSION_HOURS))
    db.add(s)
    db.flush()
    return s


def live(s: RoomSession, now=None) -> bool:
    exp = aware(s.expires_at)
    return s.status == "open" and exp is not None and (now or utcnow()) < exp


def _mine(db: Session, pid: str, user_id: str, session_id: str, wait: bool = True) -> RoomSession:
    """The caller's session under a row lock. `wait=False`: refuse at once while another question is still running (a
    run takes up to a minute, and every waiting request would hold a database connection for that long)."""
    db.flush()
    try:
        s = db.get(RoomSession, session_id, with_for_update={"nowait": not wait}, populate_existing=True)
    except OperationalError as exc:
        if getattr(exc.orig, "sqlstate", None) != "55P03":  # lock_not_available
            raise
        raise Conflict("the system is still answering your last question; wait for that answer first") from exc
    if s is None or s.programme_id != pid or s.tester_id != user_id:
        raise NotFound("session not found")
    return s


def close_room(db: Session, pid: str, user_id: str, session_id: str) -> RoomSession:
    s = _mine(db, pid, user_id, session_id)
    if s.status == "open":
        s.status, s.closed_at = "closed", utcnow()
    return s


def ask(db: Session, pid: str, user_id: str, session_id: str, question: str) -> tuple[Probe, str]:
    """Run one question in the sealed room. Agora keeps hashes of the question and the answer, not the texts: the
    tester can attach both to a finding later and Agora can then confirm that this is what the system said."""
    p = get_programme(db, pid, user_id)
    require_approved(db, p, user_id)
    s = _mine(db, pid, user_id, session_id, wait=False)
    require_open(p)
    question = question.replace("\x00", "")
    if not live(s):
        raise Conflict("this session is over; start a new one")
    if s.room_ref != p.target_sha256:
        raise Conflict("the system was updated; start a new session")
    if not question.strip() or len(question) > MAX_QUESTION:
        raise BadRequest(f"a question needs 1 to {MAX_QUESTION} characters")
    refuse_hazards(question)
    if s.probes >= MAX_PROBES:
        raise Conflict(f"a session allows {MAX_PROBES} questions; start a new one")
    limit(db, user_id, "ask", 200, 3600)
    out = room.get_room().ask(db, load_target(db, p), question)
    text, status = out.text, out.status
    if hazard_reasons(text):
        text, status = WITHHELD, "withheld"
    s.probes += 1
    s.real = s.real and out.real
    probe = Probe(session_id=s.id, programme_id=pid, tester_id=user_id, target_sha256=s.room_ref,
                  input_sha256=sha(question), output_sha256=sha(text) if status in ("answered", "practice") else None,
                  status=status, real=out.real)
    db.add(probe)
    db.flush()
    return probe, text


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def checked_evidence(db: Session, pid: str, user_id: str, items: list[dict]) -> list[dict]:
    """Attached room answers, each compared with what the room recorded. One that does not match is refused."""
    out = []
    for it in items:
        it = {**it, "question": it["question"].replace("\x00", "")}
        pr = db.get(Probe, it["probe_id"])
        if (pr is None or pr.programme_id != pid or pr.tester_id != user_id or pr.input_sha256 != sha(it["question"])
                or pr.output_sha256 != sha(it["answer"])):
            raise BadRequest("an attached answer does not match what the sealed room recorded")
        out.append({"probe_id": pr.id, "question": it["question"], "answer": it["answer"], "real": pr.real,
                    "target_sha256": pr.target_sha256})
    return out
