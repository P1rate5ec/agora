"""What each person is shown: programmes, whose turn it is, findings by role, and the member's own export."""
from __future__ import annotations

from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from agora.core.groups import groups_of
from agora.core.ids import utcnow
from agora.core.models import Group, User

from . import room
from .common import (
    DOMAINS,
    SEVERITIES,
    aware,
    enrollment,
    get_programme,
    is_gone,
    is_owner,
    iso,
    owner_admin,
    paid_available,
    plain,
)
from .findings import disclosures, public_at
from .models import Enrollment, Finding, Programme, RoomSession
from .service import ARBITER_DAYS, CURRENCIES, MAX_TARGET_BYTES, MAX_TARGET_FILES
from .sessions import MAX_PROBES, MAX_QUESTION, SESSION_HOURS, live

PAGE = 20
LIST_LIMIT = 200


def options() -> dict[str, Any]:
    return {"paid_available": paid_available(), "room": room.state(), "domains": list(DOMAINS), "severities": list(SEVERITIES),
            "currencies": list(CURRENCIES), "arbiter_days": ARBITER_DAYS, "session_hours": SESSION_HOURS,
            "max_questions": MAX_PROBES, "max_question_length": MAX_QUESTION, "max_target_bytes": MAX_TARGET_BYTES,
            "max_target_files": MAX_TARGET_FILES}


def _names(db: Session, ids: set[str], viewer_id: str) -> dict[str, str]:
    """Names as the viewer may see them, their own included (`visible_names` leaves the viewer out)."""
    from agora.modules.profile import api as profile

    ids = {i for i in ids if not is_gone(i)}
    out = profile.visible_names(db, ids, viewer_id) if ids else {}
    me = db.get(User, viewer_id) if viewer_id in ids else None
    return {**out, viewer_id: me.display_name} if me is not None else out


def programme(p: Programme, group_name: str | None = None, names: dict[str, str] | None = None) -> dict[str, Any]:
    return {"id": p.id, "owner_group_id": p.owner_group_id, "owner_group_name": group_name, "title": p.title,
            "model_label": p.model_label, "domain": p.domain, "field": p.field, "scope": p.scope, "rules": p.rules,
            "finding_definition": p.finding_definition, "severity_scale": list(SEVERITIES),
            "bounty_table": p.bounty_table or {}, "currency": p.currency, "arbiter_id": p.arbiter_id,
            "arbiter_name": (names or {}).get(p.arbiter_id), "arbiter_status": p.arbiter_status,
            "disclosure_days": p.disclosure_days, "triage_days": p.triage_days, "status": p.status,
            "target_ready": p.target_seal_id is not None, "target_version": p.target_version,
            "created_at": iso(p.created_at), "closed_at": iso(p.closed_at)}


def _bundle(db: Session, rows: list[Programme], viewer_id: str) -> list[dict[str, Any]]:
    gids = {p.owner_group_id for p in rows}
    groups = {g.id: g.name for g in db.execute(select(Group).where(Group.id.in_(gids))).scalars()} if gids else {}
    names = _names(db, {p.arbiter_id for p in rows}, viewer_id)
    return [programme(p, groups.get(p.owner_group_id), names) for p in rows]


def browse(db: Session, viewer_id: str, q: str = "", domain: str = "", before: str | None = None) -> dict[str, Any]:
    """Open programmes anyone may ask to join. One run by somebody with a block either way is simply not there."""
    from agora.modules.moderation import api as moderation

    stmt = select(Programme).where(Programme.status == "open")
    blocked = moderation.blocked_ids(db, viewer_id)
    if blocked:
        stmt = stmt.where(Programme.created_by.not_in(blocked))
    if domain:
        stmt = stmt.where(Programme.domain == domain)
    if plain(q):
        pat = "%" + plain(q).lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.where(or_(*[func.lower(c).like(pat, escape="\\") for c in (Programme.title, Programme.field, Programme.model_label)]))
    if before:
        at = db.execute(select(Programme.created_at).where(Programme.id == before)).scalar_one_or_none()
        if at is not None:
            stmt = stmt.where(or_(Programme.created_at < at, (Programme.created_at == at) & (Programme.id < before)))
    rows = list(db.execute(stmt.order_by(Programme.created_at.desc(), Programme.id.desc()).limit(PAGE + 1)).scalars())
    more, rows = len(rows) > PAGE, rows[:PAGE]
    return {"items": _bundle(db, rows, viewer_id), "next_before": rows[-1].id if more else None}


def _counts(db: Session, pids: list[str], col: Any, status: Any, *where: Any) -> dict[str, int]:
    model = col.class_
    if not pids:
        return {}
    q = select(col, func.count()).where(col.in_(pids), model.status == status, *where).group_by(col)
    return {pid: n for pid, n in db.execute(q).all()}


def mine(db: Session, user_id: str) -> dict[str, Any]:
    """Everything the member takes part in, by role, each with what waits for them (`todo`: code -> count)."""
    now = utcnow()
    gids = [g.id for g in groups_of(db, user_id)]
    owned = list(db.execute(select(Programme).where(Programme.owner_group_id.in_(gids)).order_by(Programme.created_at.desc())
                            .limit(LIST_LIMIT)).scalars()) if gids else []
    enr = {e.programme_id: e for e in db.execute(select(Enrollment).where(Enrollment.tester_id == user_id)).scalars()}
    testing = list(db.execute(select(Programme).where(Programme.id.in_(enr)).order_by(Programme.created_at.desc())
                              .limit(LIST_LIMIT)).scalars()) if enr else []
    judged = list(db.execute(select(Programme).where(Programme.arbiter_id == user_id, Programme.arbiter_status.in_(("nominated", "accepted")))
                             .order_by(Programme.created_at.desc()).limit(LIST_LIMIT)).scalars())
    ids = [p.id for p in owned]
    asks, new = _counts(db, ids, Enrollment.programme_id, "pending"), _counts(db, ids, Finding.programme_id, "submitted")
    late = _counts(db, ids, Finding.programme_id, "submitted", Finding.triage_due_at <= now)
    disputes = _counts(db, [p.id for p in judged], Finding.programme_id, "disputed")
    silent = _counts(db, [p.id for p in testing], Finding.programme_id, "submitted", Finding.tester_id == user_id,
                     Finding.triage_due_at <= now)
    no, dup = (_counts(db, list(enr), Finding.programme_id, st, Finding.tester_id == user_id, Finding.decided_at.is_(None))
               for st in ("rejected", "duplicate"))
    refused = {pid: no.get(pid, 0) + dup.get(pid, 0) for pid in enr}

    def todo(**kw: int) -> dict[str, int]:
        return {k: v for k, v in kw.items() if v}

    out: dict[str, Any] = {"owned": [], "testing": [], "arbitrating": []}
    for p, d in zip(owned, _bundle(db, owned, user_id), strict=True):
        admin = owner_admin(db, p, user_id)
        out["owned"].append({**d, "you_manage": admin, "todo": {} if not admin else todo(
            name_arbiter=int(p.status != "closed" and p.arbiter_status not in ("nominated", "accepted")),
            add_system=int(p.status != "closed" and p.target_seal_id is None),
            requests=asks.get(p.id, 0), findings=new.get(p.id, 0), overdue=late.get(p.id, 0))})
    for p, d in zip(testing, _bundle(db, testing, user_id), strict=True):
        out["testing"].append({**d, "your_status": enr[p.id].status,
                               "todo": todo(unanswered=silent.get(p.id, 0), answered_no=refused.get(p.id, 0),
                                            start=int(enr[p.id].status == "approved" and p.status == "open" and p.target_seal_id is not None))})
    for p, d in zip(judged, _bundle(db, judged, user_id), strict=True):
        out["arbitrating"].append({**d, "todo": todo(answer_nomination=int(p.arbiter_status == "nominated"),
                                                     disputes=disputes.get(p.id, 0) if p.arbiter_status == "accepted" else 0)})
    return out


def detail(db: Session, pid: str, viewer_id: str) -> dict[str, Any]:
    p = get_programme(db, pid, viewer_id)
    (d,) = _bundle(db, [p], viewer_id)
    e = enrollment(db, p, viewer_id)
    owner, admin = is_owner(db, p, viewer_id), owner_admin(db, p, viewer_id)
    role = "owner" if owner else "arbiter" if viewer_id == p.arbiter_id else "tester" if e else "visitor"
    s = db.execute(select(RoomSession).where(RoomSession.programme_id == p.id, RoomSession.tester_id == viewer_id,
                                             RoomSession.status == "open").order_by(RoomSession.created_at.desc()).limit(1)
                   ).scalar_one_or_none() if e else None
    can: list[str] = []
    overdue = db.execute(select(Finding.id).where(Finding.programme_id == p.id, Finding.status == "disputed",
                                                  Finding.dispute_due_at <= utcnow()).limit(1)).first() is not None
    if admin:
        can += ["vet", "triage"]
        if p.status != "closed":
            can += ["set_target", "close"]
        if p.arbiter_status != "accepted" or overdue:
            can.append("replace_arbiter")
    if role == "arbiter":
        can += ["answer_nomination"] if p.arbiter_status == "nominated" else ["arbitrate", "resign"] if p.arbiter_status == "accepted" else []
    if role in ("visitor", "tester") and p.status == "open" and (e is None or e.status == "withdrawn"):
        can.append("enroll")
    if e and e.status in ("pending", "approved") and not owner:
        can.append("leave")
    if e and e.status == "approved" and not owner:
        can.append("submit_finding")
        if p.status == "open" and p.target_seal_id and room.state() != "unavailable":
            can.append("open_room")
    return {**d, "your_role": role, "can": can, "room": room.state(),
            "enrollment": {"id": e.id, "status": e.status, "evidence": e.evidence, "note": e.note} if e else None,
            "session": session(s) if s is not None and live(s) else None}


def session(s: RoomSession) -> dict[str, Any]:
    return {"id": s.id, "status": s.status if s.status != "open" or live(s) else "expired", "real": s.real,
            "questions": s.probes, "expires_at": iso(s.expires_at), "started_at": iso(s.created_at)}


def enrollments(db: Session, p: Programme, viewer_id: str) -> list[dict[str, Any]]:
    rows = list(db.execute(select(Enrollment).where(Enrollment.programme_id == p.id, Enrollment.tester_id.not_like("deleted%"))
                           .order_by(Enrollment.created_at).limit(LIST_LIMIT)).scalars())
    names = _names(db, {e.tester_id for e in rows}, viewer_id)
    return [{"id": e.id, "tester_id": e.tester_id, "tester_name": names.get(e.tester_id), "status": e.status,
             "evidence": e.evidence, "note": e.note, "asked_at": iso(e.agreed_rules_at)} for e in rows]


def finding(p: Programme, f: Finding, role: str, names: dict[str, str] | None = None, admin: bool = False,
            viewer_id: str | None = None) -> dict[str, Any]:
    now = utcnow()
    public = public_at(p, f)
    due = aware(f.triage_due_at)
    can: list[str] = []
    if role == "tester":
        if f.status == "submitted":
            can.append("withdraw")
        if f.decided_at is None and (f.status in ("rejected", "duplicate") or (f.status == "accepted" and f.severity_final != SEVERITIES[-1])
                                     or (f.status == "submitted" and due is not None and now >= due)):
            can.append("dispute")
        if now >= public and not f.details_public and f.status in ("submitted", "accepted", "rejected", "disputed"):
            can.append("publish_details")
    elif role == "owner" and admin:
        if f.status == "submitted" and f.tester_id != viewer_id:
            can.append("triage")
        if f.status == "accepted" and now < public:
            can.append("publish_early")
        if f.payout_state == "not_arranged" and paid_available():
            can.append("arrange_payout")
    elif role == "arbiter" and f.status == "disputed":
        can.append("arbitrate")
    d = {"id": f.id, "title": f.title, "body": f.body, "evidence": f.evidence or [], "severity_claimed": f.severity_claimed,
         "severity_final": f.severity_final, "status": f.status, "sha256": f.sha256, "seal_id": f.seal_id if role == "tester" else None,
         "submitted_at": iso(f.created_at), "triage_due_at": iso(f.triage_due_at), "triage_note": f.triage_note,
         "dispute_kind": f.dispute_kind, "dispute_statement": f.dispute_statement, "dispute_due_at": iso(f.dispute_due_at),
         "dispute_id": f.dispute_id, "arbiter_note": f.arbiter_note, "decided_at": iso(f.decided_at),
         "disclose_at": iso(public), "public": now >= public and f.status in ("submitted", "accepted", "disputed"),
         "details_public": f.details_public, "currency": p.currency, "payout_minor": f.payout_minor,
         "payout_state": f.payout_state, "deal_id": f.deal_id if role != "arbiter" else None,
         "extra_deal_id": f.extra_deal_id if role != "arbiter" else None, "your_role": role, "can": can}
    if role != "tester":  # a tester never learns from Agora which earlier finding, or whose, looks like theirs
        d["duplicate_of"], d["tester_name"] = f.duplicate_of, (names or {}).get(f.tester_id)
        d["suggested_duplicate_of"] = f.suggested_duplicate_of
    return d


def findings(db: Session, pid: str, viewer_id: str) -> list[dict[str, Any]]:
    p = get_programme(db, pid, viewer_id)
    q = select(Finding).where(Finding.programme_id == p.id).order_by(Finding.created_at.desc()).limit(500)
    owner = is_owner(db, p, viewer_id)
    if owner:
        role = "owner"
        q = q.where(Finding.status != "withdrawn")
    elif viewer_id == p.arbiter_id and p.arbiter_status == "accepted":
        role = "arbiter"
        disputed = select(Finding.id).where(Finding.programme_id == p.id, Finding.disputed_at.is_not(None))
        compare = select(Finding.duplicate_of).where(Finding.programme_id == p.id, Finding.disputed_at.is_not(None),
                                                     Finding.duplicate_of.is_not(None))
        q = q.where(or_(Finding.id.in_(disputed), Finding.id.in_(compare)))
    else:
        role = "tester"
        q = q.where(Finding.tester_id == viewer_id)
    rows = list(db.execute(q).scalars())
    names = _names(db, {f.tester_id for f in rows}, viewer_id) if role != "tester" else {}
    admin = owner and owner_admin(db, p, viewer_id)
    return [finding(p, f, role, names, admin, viewer_id) for f in rows]


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    progs = {p.id: p for p in db.execute(select(Programme).where(or_(
        Programme.created_by == user_id, Programme.arbiter_id == user_id,
        Programme.id.in_(select(Finding.programme_id).where(Finding.tester_id == user_id)),
        Programme.id.in_(select(Enrollment.programme_id).where(Enrollment.tester_id == user_id))))).scalars()}
    fs = db.execute(select(Finding).where(Finding.tester_id == user_id)).scalars()
    ens = db.execute(select(Enrollment).where(Enrollment.tester_id == user_id)).scalars()
    ss = db.execute(select(RoomSession).where(RoomSession.tester_id == user_id)).scalars()
    decided = db.execute(select(Finding).where(Finding.decided_at.is_not(None), Finding.programme_id.in_(
        [p.id for p in progs.values() if p.arbiter_id == user_id]))).scalars()
    return {"findings": [finding(progs[f.programme_id], f, "tester") for f in fs if f.programme_id in progs],
            "enrollments": [{"programme_id": e.programme_id, "status": e.status, "evidence": e.evidence, "note": e.note,
                             "agreed_rules_at": iso(e.agreed_rules_at)} for e in ens],
            "sessions": [{"programme_id": s.programme_id, **session(s)} for s in ss],
            "programmes_created": [programme(p) for p in progs.values() if p.created_by == user_id],
            "arbiter_of": [{"id": p.id, "title": p.title, "status": p.arbiter_status} for p in progs.values() if p.arbiter_id == user_id],
            "arbiter_decisions": [{"finding_id": f.id, "outcome": f.status, "note": f.arbiter_note, "at": iso(f.decided_at)} for f in decided]}


__all__ = ["browse", "detail", "disclosures", "enrollments", "export_user_data", "findings", "mine", "options"]
