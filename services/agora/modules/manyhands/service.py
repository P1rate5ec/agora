"""The proposer's side: write a draft, freeze (seal) it, close sign-ups, move the deadline, cancel or delete."""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from agora.core import events, groups
from agora.core.errors import BadRequest, Conflict
from agora.core.ids import utcnow

from . import schema as sch
from .common import OPEN, active, aware, check_texts, labs_of, past_deadline, tell, to_utc
from .models import MHProtocolVersion, MHStudy
from .terms import RULES, draft_terms

log = logging.getLogger("agora.manyhands")
MAX_AHEAD = timedelta(days=730)


def sha(o: Any) -> str:
    return hashlib.sha256(json.dumps(o, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def add_problem(s: MHStudy, code: str) -> None:
    if code not in (s.problems or []):
        s.problems = [*(s.problems or []), code]


def seal(db: Session, owner_id: str, digest: str, kind: str, meta: dict) -> str | None:
    """A timestamp from the seal service, or None (the caller records that, so it can be retried)."""
    try:
        from agora.modules.seal import api as seals

        with db.begin_nested():
            return seals.seal_hash(db, owner_id, digest, kind, meta)["seal_id"]
    except Exception as exc:  # noqa: BLE001 - seal off or failing must not lose the work; the fingerprint is kept
        log.warning("seal of %s failed (%s)", kind, type(exc).__name__)
        return None


def _check(db: Session, proposer_id: str, data: dict) -> None:
    """Rules for the fields being written (create and edit)."""
    if "title" in data and not data["title"].strip():
        raise BadRequest("give the study a title")
    if data.get("authorship_rule") is not None and data["authorship_rule"] not in RULES:
        raise BadRequest(f"authorship_rule must be one of {RULES}")
    if data.get("group_id"):
        groups.require_member(db, data["group_id"], proposer_id)
    if data.get("data_schema"):
        errs = sch.check_schema(data["data_schema"])
        if errs:
            raise BadRequest("; ".join(errs[:10]))
        data["data_schema"] = sch.ordered(data["data_schema"])
    spec = data.get("data_schema") or {}
    texts = [data.get(k) or "" for k in ("title", "summary", "protocol", "authorship_terms")]
    texts += [*(data.get("materials") or []), *(data.get("required_methods") or [])]
    for name, f in (spec.get("fields") or {}).items():
        texts += [name, f.get("help", ""), *f.get("values", [])]
    check_texts("\n".join(texts))
    if "deadline" in data:
        data["deadline"] = to_utc(data["deadline"])


def create_study(db: Session, proposer_id: str, data: dict) -> MHStudy:
    _check(db, proposer_id, data)
    if data["min_labs"] > data["target_labs"]:
        raise BadRequest("the minimum number of labs cannot be above the number of places")
    s = MHStudy(proposer_id=proposer_id, **data)
    db.add(s)
    db.flush()
    return s


def edit_study(db: Session, s: MHStudy, data: dict) -> MHStudy:
    if s.status != "draft":
        raise Conflict("protocol is frozen; it cannot be edited after sealing")
    data = {k: v for k, v in data.items() if v is not None or k in ("deadline", "group_id")}
    _check(db, s.proposer_id, data)
    if data.get("min_labs", s.min_labs) > data.get("target_labs", s.target_labs):
        raise BadRequest("the minimum number of labs cannot be above the number of places")
    for k, v in data.items():
        setattr(s, k, v)
    s.protocol_version += 1
    db.flush()
    return s


def delete_draft(db: Session, s: MHStudy) -> None:
    if s.status != "draft":
        raise Conflict("only a draft can be deleted; cancel a frozen study instead")
    db.delete(s)
    db.flush()


def snapshot(s: MHStudy) -> dict:
    keys = ("title", "summary", "protocol", "materials", "required_methods", "data_schema", "target_labs", "min_labs",
            "ethics_required", "authorship_rule", "authorship_terms")
    return {**{k: getattr(s, k) for k in keys}, "version": s.protocol_version,
            "deadline": aware(s.deadline).isoformat() if s.deadline else None}  # type: ignore[union-attr]


def freeze(db: Session, s: MHStudy) -> MHStudy:
    """Seal protocol + materials + data format + terms and open sign-ups."""
    if s.status != "draft":
        raise Conflict("already frozen")
    if not s.protocol.strip() or not s.data_schema or s.deadline is None:
        raise BadRequest("a protocol, the data fields and a deadline are needed before freezing")
    errs = sch.check_schema(s.data_schema)
    if errs:
        raise BadRequest("; ".join(errs[:10]))
    if past_deadline(s):
        raise BadRequest("deadline must be in the future")
    if aware(s.deadline) > utcnow() + MAX_AHEAD:  # type: ignore[operator]
        raise BadRequest("set a deadline within two years")
    snap = snapshot(s)
    s.protocol_hash = sha(snap)
    s.frozen_terms = draft_terms(s, s.protocol_hash)
    s.terms_hash = hashlib.sha256(s.frozen_terms.encode()).hexdigest()
    s.seal_id = seal(db, s.proposer_id, s.protocol_hash, "manyhands_protocol",
                     {"study_id": s.id, "version": s.protocol_version})
    if s.seal_id is None:
        add_problem(s, "protocol_seal")
    s.status = "recruiting"
    db.add(MHProtocolVersion(study_id=s.id, version=s.protocol_version, snapshot=snap, sha256=s.protocol_hash))
    db.flush()
    events.publish(db, "manyhands.frozen", {"study_id": s.id, "version": s.protocol_version, "sha256": s.protocol_hash})
    return s


def close_signups(db: Session, s: MHStudy) -> MHStudy:
    if s.status != "recruiting":
        raise Conflict("sign-ups are not open")
    if len(active(labs_of(db, s.id))) < s.min_labs:
        raise Conflict(f"at least {s.min_labs} labs must have signed before sign-ups can close")
    s.status = "closed"
    db.flush()
    return s


def reopen_signups(db: Session, s: MHStudy) -> MHStudy:
    from .release import readiness

    if s.status != "closed":
        raise Conflict("sign-ups are not closed")
    if past_deadline(s) or readiness(db, s)[0]:
        raise Conflict("the study is past sign-ups: its results are due")
    s.status = "recruiting"
    db.flush()
    return s


def extend_deadline(db: Session, s: MHStudy, deadline: datetime) -> MHStudy:
    """Later only. The sealed protocol and terms stay as signed (they say the deadline may move later)."""
    from .release import readiness

    if s.status not in OPEN:
        raise Conflict("only a running study has a deadline to move")
    if readiness(db, s)[0]:
        raise Conflict("results are already due; release them")
    new = to_utc(deadline)
    if new <= max(utcnow(), aware(s.deadline)):  # type: ignore[type-var,operator]
        raise BadRequest("the new deadline must be later than the current one and in the future")
    if new > utcnow() + MAX_AHEAD:  # type: ignore[operator]
        raise BadRequest("set a deadline within two years")
    s.deadline, s.short_notified_at = new, None
    for lab in active(labs_of(db, s.id)):
        lab.reminded_at = None
        tell(db, lab.rep_user_id, "deadline_moved", "The deadline of a study moved later", s)
    db.flush()
    return s


def cancel(db: Session, s: MHStudy, reason: str) -> MHStudy:
    """Ends a running study. Sealed data is never pooled or shown to anyone else."""
    from .release import readiness

    if s.status == "draft":
        raise Conflict("delete a draft instead")
    if s.status not in OPEN:
        raise Conflict("this study is already over")
    if readiness(db, s)[0]:
        raise Conflict("results are due; they cannot be withheld by cancelling")
    check_texts(reason)
    s.status, s.cancelled_reason = "cancelled", reason.strip()[:500]
    for lab in active(labs_of(db, s.id)):
        tell(db, lab.rep_user_id, "cancelled", "A study you signed up to was cancelled", s)
    db.flush()
    return s
