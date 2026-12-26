"""Outside Testers: verified specialists try to fault an AI system in a sealed room for a bounty. Correctness testing
only (hazards.py). This file: programmes, the arbiter's consent, the system under test, and who may test.
Sessions are in sessions.py, findings and disputes in findings.py, time and deletion in lifecycle.py."""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.groups import require_group_admin
from agora.core.ids import utcnow

from . import people
from .common import (
    DOMAINS,
    SEVERITIES,
    admin_ids,
    enrollment,
    get_programme,
    is_owner,
    limit,
    notify,
    paid_available,
    plain,
    required,
)
from .hazards import refuse_hazards
from .models import Enrollment, Finding, Programme, RoomSession

CURRENCIES = ("USD", "EUR", "GBP")
MAX_BOUNTY_MINOR = 100_000_000
MAX_TARGET_BYTES = 480_000
MAX_TARGET_FILES = 20
ARBITER_DAYS = 14
FILE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")


# --- programmes ------------------------------------------------------------------------------------------
def create_programme(db: Session, user_id: str, data: dict) -> Programme:
    gid = data["owner_group_id"]
    require_group_admin(db, gid, user_id)
    if data["domain"] not in DOMAINS:
        raise BadRequest(f"domain must be one of {', '.join(DOMAINS)} (no hazardous domains)")
    texts = {k: required(data[k], label, n) for k, label, n in (
        ("title", "the title", 200), ("model_label", "the system's name", 200), ("field", "the field", 80),
        ("scope", "the scope", 8000), ("rules", "the rules", 8000), ("finding_definition", "what counts as a finding", 4000))}
    refuse_hazards(*texts.values())
    _check_text(*texts.values())
    table = _bounties(data.get("bounty_table") or {})
    currency = str(data.get("currency") or "USD").strip().upper()
    if currency not in CURRENCIES:
        raise BadRequest(f"currency must be one of {', '.join(CURRENCIES)}")
    people.require_neutral_arbiter(db, gid, user_id, data["arbiter_id"], [])
    limit(db, user_id, "programme", 10, 86400)
    p = Programme(owner_group_id=gid, created_by=user_id, domain=data["domain"], bounty_table=table, currency=currency,
                  arbiter_id=data["arbiter_id"], disclosure_days=_between(data.get("disclosure_days", 90), 7, 365),
                  triage_days=_between(data.get("triage_days", 14), 3, 60), **{**texts, "field": " ".join(texts["field"].lower().split())})
    if p.triage_days >= p.disclosure_days:
        raise BadRequest("the time to answer must be shorter than the time until findings become public")
    db.add(p)
    db.flush()
    notify(db, p.arbiter_id, "You are asked to be the independent arbiter of a testing programme", p)
    events.publish(db, "outsidetesters.programme_created", {"programme_id": p.id, "group_id": gid})
    return p


def _between(v: object, low: int, high: int) -> int:
    return max(low, min(high, int(v)))  # type: ignore[call-overload]


def _bounties(raw: dict) -> dict[str, int]:
    table = {k: int(v) for k, v in raw.items() if int(v) != 0}
    if set(raw) - set(SEVERITIES) or any(not 0 < v <= MAX_BOUNTY_MINOR for v in table.values()):
        raise BadRequest(f"bounties are per severity ({', '.join(SEVERITIES)}) and must be 0 or a positive amount")
    levels = [table[s] for s in SEVERITIES if s in table]
    if levels != sorted(levels):
        raise BadRequest("a more serious finding cannot earn less than a smaller one")
    if table and not paid_available():
        raise Conflict("bounties are not available on this server yet; leave them at 0 for an unpaid programme")
    return table


def _check_text(*texts: str) -> None:
    from agora.modules.moderation import api as moderation

    if not moderation.check_text("\n".join(texts))[0]:
        raise BadRequest("the text breaks the content rules")


def close_programme(db: Session, pid: str, user_id: str) -> Programme:
    """No new testers or sessions. Findings already sent in keep their deadlines, their arbiter and their public date."""
    p = get_programme(db, pid, user_id, lock=True)
    require_group_admin(db, p.owner_group_id, user_id)
    if p.status == "closed":
        return p
    p.status, p.closed_at = "closed", utcnow()
    end_sessions(db, p)
    db.execute(update(Enrollment).where(Enrollment.programme_id == p.id, Enrollment.status == "pending")
               .values(status="rejected", note="The programme closed.", decided_at=utcnow()))
    notify(db, tester_ids(db, p), "A testing programme closed: findings already sent in still count", p)
    events.publish(db, "outsidetesters.programme_closed", {"programme_id": p.id, "group_id": p.owner_group_id})
    return p


def tester_ids(db: Session, p: Programme, status: str = "approved") -> list[str]:
    return list(db.execute(select(Enrollment.tester_id).where(Enrollment.programme_id == p.id, Enrollment.status == status)
                           ).scalars())


# --- arbiter -----------------------------------------------------------------------------------------------
def arbiter_respond(db: Session, pid: str, user_id: str, accept: bool) -> Programme:
    p = get_programme(db, pid, user_id, lock=True)
    if user_id != p.arbiter_id:
        raise NotFound("programme not found") if not is_owner(db, p, user_id) else Forbidden("only the named arbiter")
    if p.arbiter_status == ("accepted" if accept else "declined"):
        return p
    if p.arbiter_status != "nominated":
        raise Conflict("you already answered")
    if accept:
        people.require_neutral_arbiter(db, p.owner_group_id, p.created_by, user_id, open_dispute_testers(db, p))
        p.arbiter_status = "accepted"
        waiting = list(db.execute(select(Finding).where(Finding.programme_id == p.id, Finding.status == "disputed")).scalars())
        for f in waiting:  # disputes the previous arbiter left behind get a fresh, full period
            f.dispute_due_at, f.reminded = utcnow() + timedelta(days=ARBITER_DAYS), ""
        if waiting:
            notify(db, user_id, "Findings wait for your decision as arbiter", p)
        if p.status == "awaiting_arbiter":
            p.status = "open"
            events.publish(db, "outsidetesters.programme_opened", {"programme_id": p.id, "group_id": p.owner_group_id})
    else:
        p.arbiter_status = "declined"
    notify(db, admin_ids(db, p.owner_group_id), "The arbiter accepted: your programme is open" if accept
           else "The arbiter declined: name another one", p)
    return p


def arbiter_resign(db: Session, pid: str, user_id: str) -> Programme:
    p = get_programme(db, pid, user_id, lock=True)
    if user_id != p.arbiter_id or p.arbiter_status != "accepted":
        raise Forbidden("only the arbiter can step down")
    lose_arbiter(db, p, "resigned")
    return p


def lose_arbiter(db: Session, p: Programme, why: str) -> None:
    p.arbiter_status = why
    if p.status == "open":
        p.status = "awaiting_arbiter"
    notify(db, admin_ids(db, p.owner_group_id), "Your programme has no arbiter any more: name another one", p)


def open_dispute_testers(db: Session, p: Programme) -> list[str]:
    return list(db.execute(select(Finding.tester_id).where(Finding.programme_id == p.id, Finding.status == "disputed")
                           .distinct()).scalars())


def replace_arbiter(db: Session, pid: str, user_id: str, arbiter_id: str) -> Programme:
    """Only when there is no working arbiter: nobody accepted, the arbiter left, or a dispute waits past its date.
    An owner can never swap an arbiter who is doing the job."""
    p = get_programme(db, pid, user_id, lock=True)
    require_group_admin(db, p.owner_group_id, user_id)
    if p.arbiter_status == "accepted" and not _dispute_overdue(db, p):
        raise Conflict("the arbiter accepted and is on time, so you cannot replace them")
    if arbiter_id == p.arbiter_id:
        raise Conflict("this person was already asked")
    people.require_neutral_arbiter(db, p.owner_group_id, user_id, arbiter_id, open_dispute_testers(db, p))
    if _took_part(db, p, arbiter_id):
        raise BadRequest("the arbiter must be independent: this person tests or tested in this programme")
    limit(db, user_id, "arbiter", 10, 86400)
    p.arbiter_id, p.arbiter_status = arbiter_id, "nominated"
    if p.status == "open":
        p.status = "awaiting_arbiter"
    notify(db, arbiter_id, "You are asked to be the independent arbiter of a testing programme", p)
    return p


def _took_part(db: Session, p: Programme, user_id: str) -> bool:
    e = enrollment(db, p, user_id)
    if e is not None and e.status in ("pending", "approved"):
        return True
    return db.execute(select(Finding.id).where(Finding.programme_id == p.id, Finding.tester_id == user_id).limit(1)
                      ).first() is not None


def _dispute_overdue(db: Session, p: Programme) -> bool:
    return db.execute(select(Finding.id).where(Finding.programme_id == p.id, Finding.status == "disputed",
                                               Finding.dispute_due_at <= utcnow()).limit(1)).first() is not None


# --- the system under test ---------------------------------------------------------------------------------
def set_target(db: Session, pid: str, user_id: str, files: dict[str, str]) -> Programme:
    """Store the owner's program sealed (server-encrypted). It is only ever run in the sealed room; no route returns
    it. A new version ends the sessions that were testing the old one."""
    p = get_programme(db, pid, user_id, lock=True)
    require_group_admin(db, p.owner_group_id, user_id)
    if p.status == "closed":
        raise Conflict("the programme is closed")
    if "main.py" not in files or len(files) > MAX_TARGET_FILES:
        raise BadRequest(f"the system needs a file called main.py, and at most {MAX_TARGET_FILES} files")
    total = 0
    for name, data in files.items():
        if not FILE_NAME.match(name):
            raise BadRequest("file names may use letters, digits, dots, dashes and underscores only")
        try:
            total += len(base64.b64decode(data, validate=True))
        except (binascii.Error, ValueError) as exc:
            raise BadRequest("files must be base64") from exc
    if not 0 < total <= MAX_TARGET_BYTES:
        raise BadRequest(f"the files may be {MAX_TARGET_BYTES // 1000} kB together at most, and not empty")
    limit(db, user_id, "target", 30, 86400)
    from agora.modules.seal import api as seal

    raw = json.dumps(files, sort_keys=True).encode()
    s = seal.seal_payload(db, user_id, raw, "outsidetesters_system", {"programme_id": p.id}, store_ciphertext=True)
    p.target_seal_id, p.target_sha256, p.target_by = s["seal_id"], s["sha256"], user_id
    p.target_version += 1
    end_sessions(db, p)
    notify(db, tester_ids(db, p), "The system under test was updated: start a new session", p)
    return p


def load_target(db: Session, p: Programme) -> dict[str, bytes]:
    from agora.modules.seal import api as seal

    raw = seal.owner_payload(db, p.target_seal_id, p.target_by) if p.target_seal_id and p.target_by else None
    if raw is None or hashlib.sha256(raw).hexdigest() != p.target_sha256:
        raise Conflict("the owner has not put the system in the sealed room yet")
    return {n: base64.b64decode(d) for n, d in json.loads(raw).items()}


def end_sessions(db: Session, p: Programme, tester_id: str | None = None, status: str = "closed") -> None:
    q = update(RoomSession).where(RoomSession.programme_id == p.id, RoomSession.status == "open")
    db.execute((q.where(RoomSession.tester_id == tester_id) if tester_id else q).values(status=status, closed_at=utcnow()))


# --- testers -------------------------------------------------------------------------------------------------
def require_open(p: Programme) -> None:
    if p.status != "open":
        raise Conflict("the programme is closed" if p.status == "closed"
                       else "the programme is paused until it has an independent arbiter")


def enroll(db: Session, pid: str, user_id: str, agree_to_rules: bool, independent: bool) -> Enrollment:
    p = get_programme(db, pid, user_id, lock=True)
    require_open(p)
    if not (agree_to_rules and independent):
        raise BadRequest("you must agree to the rules and confirm that you have no tie to the owner or the arbiter")
    if user_id == p.arbiter_id:
        raise Forbidden("the arbiter cannot also be a tester")
    if is_owner(db, p, user_id):
        raise Forbidden("members of the owner group cannot be outside testers")
    e = enrollment(db, p, user_id)
    if e and e.status in ("pending", "approved"):
        return e
    if e and e.status in ("rejected", "revoked"):
        raise Conflict("the owner already decided about you in this programme")
    limit(db, user_id, "enroll", 20, 86400)
    ev = people.tester_evidence(db, user_id, p.field)
    if not ev:
        raise Forbidden("verified credentials in this field are required: connect your ORCID iD so that Agora can "
                        "check your papers")
    why = people.owner_ties(db, p.owner_group_id, p.created_by, user_id) or people.ties(db, user_id, [p.arbiter_id], "the arbiter")
    if why:
        raise Forbidden("outside testers must be independent of the owner and the arbiter; you do not qualify here: " + "; ".join(why))
    if e is None:
        e = Enrollment(programme_id=p.id, tester_id=user_id)
        db.add(e)
    e.evidence, e.agreed_rules_at, e.status, e.note, e.decided_at = ev, utcnow(), "pending", "", None
    db.flush()
    notify(db, admin_ids(db, p.owner_group_id), "Somebody asks to test your system", p)
    return e


def vet(db: Session, pid: str, user_id: str, enrollment_id: str, approve: bool, note: str = "") -> Enrollment:
    """Approve or refuse a pending request; for an approved tester, `approve=False` ends their access."""
    p = get_programme(db, pid, user_id, lock=True)
    require_group_admin(db, p.owner_group_id, user_id)
    e = db.get(Enrollment, enrollment_id)
    if e is None or e.programme_id != p.id:
        raise NotFound("enrollment not found")
    if e.status == "approved" and approve:
        return e
    if e.status not in (("pending",) if approve else ("pending", "approved")):
        raise Conflict("this request is no longer open")
    note = plain(note)[:1000]
    if approve:
        require_open(p)
        if (people.owner_ties(db, p.owner_group_id, p.created_by, e.tester_id)
                or people.ties(db, e.tester_id, [p.arbiter_id], "the arbiter")):
            raise Conflict("this person is no longer independent of your group or the arbiter")
        e.status = "approved"
        title = "You were accepted as an outside tester"
    elif e.status == "pending":
        e.status, title = "rejected", "Your request to test was not accepted"
    else:
        if not note:
            raise BadRequest("say why you end this tester's access")
        end_sessions(db, p, e.tester_id)
        e.status, title = "revoked", "Your access to a testing programme ended: findings you sent in still count"
    e.note, e.decided_at = note, utcnow()
    db.flush()
    notify(db, e.tester_id, title, p)
    return e


def withdraw(db: Session, pid: str, user_id: str) -> Enrollment:
    p = get_programme(db, pid, user_id, lock=True)
    e = enrollment(db, p, user_id)
    if e is None or e.status not in ("pending", "approved", "withdrawn"):
        raise Conflict("you do not take part in this programme")
    if e.status != "withdrawn":
        end_sessions(db, p, user_id)
        e.status, e.decided_at = "withdrawn", utcnow()
    return e


def require_approved(db: Session, p: Programme, user_id: str) -> Enrollment:
    e = enrollment(db, p, user_id)
    if e is None or e.status != "approved" or is_owner(db, p, user_id):
        raise HTTPException(status_code=403, detail="approved testers only")
    return e
