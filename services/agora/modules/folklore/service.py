"""The Folklore File lifecycle.

Blindness rules: reviewers never see the count or the submitter; the submitter sees only a status; members see a
confirmation band, never who. A vote never changes a status: only the batch `run_maintenance` does, so the moment an
entry turns visible cannot be tied to one reviewer's vote.
"""
from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.notify import notify
from agora.jobs import each_item

from . import insiders
from .checks import clean, names_individual, names_member
from .insiders import independent_count, is_insider, tied
from .models import FolkloreReport, Review, Statement

SCOPE_KINDS = ("field", "method", "instrument", "process", "venue", "funder", "organisation")
MAX_DISPUTE_RATIO = 0.34
TTL_DAYS = 365
REPORTS_TO_HIDE = 3
NOT_FOUND = "not found"
NAMED_PERSON = ("Statements must be about a method, instrument, process or organisation-level practice, "
                "not about named individuals. Please rephrase without names.")
REPORT_REASONS = ("spam", "harassment", "hate", "sexual", "violence", "self_harm", "impersonation", "scam", "minor", "other")
OPEN = ("pending", "visible", "stale")  # statuses the batch job and the reviewers work on


def flag_enabled() -> bool:
    return os.environ.get("AGORA_FLAG_FOLKLORE", "0") == "1"


def min_confirmations() -> int:
    try:
        return max(3, int(os.environ.get("AGORA_FOLKLORE_K", "5")))
    except ValueError:
        return 5


def band(n: int) -> str:
    if n >= 25:
        return "25+"
    if n >= 10:
        return "10-24"
    return f"{min_confirmations()}-9"


def _aware(dt: datetime | None) -> datetime | None:
    return dt if dt is None or dt.tzinfo else dt.replace(tzinfo=UTC)


def _locked(db: Session, statement_id: str) -> Statement | None:
    return db.scalar(select(Statement).where(Statement.id == statement_id).with_for_update()
                     .execution_options(populate_existing=True))


# ---------------------------------------------------------------- submit and review
def submit(db: Session, user_id: str, scope_kind: str, scope_name: str, text: str) -> Statement:
    raw_scope = clean(scope_name)
    scope_name = raw_scope.casefold()
    text = clean(text)
    if scope_kind not in SCOPE_KINDS:
        raise BadRequest("scope_kind must be one of " + ", ".join(SCOPE_KINDS))
    if not scope_name or not 10 <= len(text) <= 1000:
        raise BadRequest("scope name and a statement of 10 to 1000 characters are required")
    if not is_insider(db, user_id, scope_name):
        raise Forbidden("Only verified insiders of this subject can write about it: one of your verified papers or "
                        "badges must name it.")
    both = f"{raw_scope}. {text}"
    from agora.modules.moderation import api as mod_api

    if not mod_api.check_text(both)[0]:
        raise BadRequest("statement was not accepted by the content filter; please rephrase")
    dup = db.scalar(select(Statement.id).where(
        Statement.submitter_id == user_id, Statement.scope_name == scope_name,
        func.lower(Statement.text) == text.lower(), Statement.status.not_in(("withdrawn", "expired"))))
    if dup:
        raise Conflict("you already submitted this statement")
    # The name check comes last and after the daily limit: its answer says whether a name belongs to a member, so
    # nobody may ask it freely (a refused statement gives its place in the limit back, an accepted one does not).
    if not mod_api.allow_action(db, user_id, "folklore.submit", 5, 86400):
        raise Conflict("too many statements today")
    if names_individual(both, frozenset(scope_name.split())) or names_member(db, both):  # a verified term is no person
        raise BadRequest(NAMED_PERSON)
    st = Statement(scope_kind=scope_kind, scope_name=scope_name, text=text, submitter_id=user_id)
    db.add(st)
    db.flush()
    insiders.invite(db, st)
    return st


def pending_reviews(db: Session, user_id: str) -> list[dict[str, Any]]:
    rows = db.execute(select(Review, Statement).join(Statement, Statement.id == Review.statement_id)
                      .where(Review.reviewer_id == user_id, Statement.status.in_(OPEN))
                      .order_by(Statement.scope_name, Review.id).limit(200)).all()
    out = []
    for rv, st in rows:
        fresh = rv.voted_at is not None and _aware(rv.voted_at) >= utcnow() - timedelta(days=TTL_DAYS)
        if rv.vote == "asked" or not fresh:
            out.append({"review_id": rv.id, "scope": {"kind": st.scope_kind, "name": st.scope_name}, "text": st.text,
                        "reconfirm": rv.vote != "asked"})
    return out


def vote(db: Session, user_id: str, review_id: str, choice: str) -> None:
    rv = db.scalar(select(Review).where(Review.id == review_id).with_for_update())
    st = db.get(Statement, rv.statement_id) if rv is not None else None
    if rv is None or st is None or rv.reviewer_id != user_id or st.status not in OPEN:
        raise NotFound(NOT_FOUND)
    if choice not in ("confirm", "dispute", "abstain"):
        raise BadRequest("vote must be confirm, dispute or abstain")
    rv.vote, rv.voted_at = choice, utcnow()
    db.flush()


# ---------------------------------------------------------------- batch status, decay
def evaluate(db: Session, st: Statement) -> str:
    cutoff = utcnow() - timedelta(days=TTL_DAYS)
    rows = db.execute(select(Review).where(Review.statement_id == st.id, Review.vote.in_(("confirm", "dispute")))
                      ).scalars().all()
    fresh = [r for r in rows if r.voted_at is not None and _aware(r.voted_at) >= cutoff]
    cache: dict = {}
    ok_ids = insiders.reachable(db, [r.reviewer_id for r in fresh])
    fresh = [r for r in fresh if r.reviewer_id in ok_ids and not tied(db, st.submitter_id, r.reviewer_id, cache)]
    confirmers = [r.reviewer_id for r in fresh if r.vote == "confirm"]
    disputes = sum(1 for r in fresh if r.vote == "dispute")
    n = independent_count(db, confirmers, cache) if confirmers else 0
    st.confirm_count = n
    if n >= min_confirmations() and disputes / max(1, len(confirmers) + disputes) < MAX_DISPUTE_RATIO:
        st.last_confirmed_at = max(_aware(r.voted_at) for r in fresh if r.vote == "confirm")
        return "visible"
    if st.status in ("visible", "stale"):
        last = _aware(st.last_confirmed_at)
        return "expired" if last and last < utcnow() - timedelta(days=2 * TTL_DAYS) else "stale"
    return "expired" if _aware(st.created_at) < cutoff else "pending"


_TELL_SUBMITTER = {
    "visible": "Your folklore statement was confirmed and is now visible",
    "stale": "Your folklore statement needs fresh confirmations",
    "expired": "Your folklore statement was not confirmed in time",
}


def _maintain(db: Session, statement_id: str) -> bool:
    st = _locked(db, statement_id)
    if st is None or st.status not in OPEN:
        return False
    was, st.status = st.status, evaluate(db, st)
    if st.status != was:
        if st.status == "stale":
            for rv in db.scalars(select(Review).where(Review.statement_id == st.id, Review.vote == "confirm")):
                notify(db, rv.reviewer_id, "folklore.reconfirm", "Is this still true in your field?", "", {"review_id": rv.id})
        notify(db, st.submitter_id, "folklore.status", _TELL_SUBMITTER.get(st.status, "Your folklore statement changed"),
               "", {"statement_id": st.id})
    if st.status in ("pending", "stale"):
        insiders.invite(db, st)  # people who became insiders since the statement was written
    return st.status != was


def run_maintenance(db: Session) -> dict[str, int]:
    """One statement at a time: a failure keeps the others' results, and no statement stays locked for the whole run."""
    changed = 0
    ids = list(db.scalars(select(Statement.id).where(Statement.status.in_(OPEN)).order_by(Statement.id)))
    for sid in ids:
        with each_item(db, f"folklore statement {sid}"):
            changed += _maintain(db, sid)
    return {"checked": len(ids), "changed": changed}


# ---------------------------------------------------------------- reading, reports, takedown
def entry_view(st: Statement) -> dict[str, Any]:
    return {"id": st.id, "scope": {"kind": st.scope_kind, "name": st.scope_name}, "scope_kind": st.scope_kind,
            "scope_name": st.scope_name, "text": st.text, "confirmations": band(st.confirm_count),
            "last_confirmed": st.last_confirmed_at.strftime("%Y-%m") if st.last_confirmed_at else None}


def entries(db: Session, scope_kind: str = "", scope_name: str = "", q: str = "", offset: int = 0,
            viewer_id: str | None = None) -> list[dict[str, Any]]:
    stmt = select(Statement).where(Statement.status == "visible")
    if scope_kind:
        stmt = stmt.where(Statement.scope_kind == scope_kind)
    if scope_name:
        stmt = stmt.where(Statement.scope_name == clean(scope_name).casefold())
    if clean(q):
        needle = clean(q).casefold().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(or_(func.lower(Statement.text).like(f"%{needle}%", escape="\\"),
                              Statement.scope_name.like(f"%{needle}%", escape="\\")))
    rows = db.execute(stmt.order_by(Statement.scope_name, Statement.id).offset(max(0, offset)).limit(200)).scalars()
    out = [entry_view(s) for s in rows]
    if viewer_id and out:
        mine = set(db.scalars(select(FolkloreReport.statement_id).where(
            FolkloreReport.reporter_id == viewer_id, FolkloreReport.statement_id.in_([e["id"] for e in out]))))
        out = [{**e, "reported": e["id"] in mine} for e in out]
    return out


def mine(db: Session, user_id: str) -> list[dict[str, Any]]:
    rows = db.execute(select(Statement).where(Statement.submitter_id == user_id)
                      .order_by(Statement.created_at.desc()).limit(200)).scalars().all()
    out = []
    for s in rows:
        enough = None
        if s.status == "pending":  # a yes/no only, never how many insiders exist
            asked = db.scalar(select(func.count(Review.id)).where(Review.statement_id == s.id)) or 0
            enough = asked >= min_confirmations()
        out.append({"id": s.id, "scope": {"kind": s.scope_kind, "name": s.scope_name}, "scope_kind": s.scope_kind,
                    "scope_name": s.scope_name, "text": s.text, "status": s.status,
                    "confirmations": band(s.confirm_count) if s.status == "visible" else None,
                    "enough_insiders": enough, "can_withdraw": s.status in (*OPEN, "hidden")})
    return out


def withdraw(db: Session, user_id: str, statement_id: str) -> None:
    st = _locked(db, statement_id)
    if st is None or st.submitter_id != user_id:
        raise NotFound(NOT_FOUND)
    if st.status == "taken_down":
        raise Conflict("this statement was taken down by a moderator")
    st.status = "withdrawn"
    db.flush()


def report(db: Session, user_id: str, statement_id: str, reason: str) -> dict[str, Any]:
    from agora.modules.moderation import api as mod_api

    st = _locked(db, statement_id)
    if st is None or st.status not in ("visible", "hidden"):
        raise NotFound(NOT_FOUND)
    exists = db.scalar(select(FolkloreReport.id).where(FolkloreReport.statement_id == st.id,
                                                       FolkloreReport.reporter_id == user_id))
    if exists is None:
        if st.status != "visible":
            raise NotFound(NOT_FOUND)
        if not mod_api.allow_action(db, user_id, "folklore.report", 10, 86400):
            raise Conflict("too many reports today")
        reason = clean(reason)
        try:
            with db.begin_nested():
                db.add(FolkloreReport(statement_id=st.id, reporter_id=user_id, reason=reason[:200]))
                db.flush()
        except IntegrityError:
            return {"reported": True}
        code = reason.lower() if reason.lower() in REPORT_REASONS else "other"
        mod_api.report(db, user_id, "other", f"folklore_statement:{st.id}", code, reason[:2000] or "report")
    n = db.scalar(select(func.count(FolkloreReport.id)).where(FolkloreReport.statement_id == st.id,
                                                              FolkloreReport.resolved_at.is_(None))) or 0
    if n >= REPORTS_TO_HIDE and st.status == "visible":
        st.prior_status, st.status = st.status, "hidden"  # waits for a moderator: takedown or restore
    db.flush()
    return {"reported": True}


def staff_statements(db: Session, status: str, limit: int = 100) -> list[dict[str, Any]]:
    out = []
    for st in db.scalars(select(Statement).where(Statement.status == status).order_by(Statement.updated_at.desc()).limit(limit)):
        reasons = list(db.scalars(select(FolkloreReport.reason).where(FolkloreReport.statement_id == st.id)))
        out.append({**entry_view(st), "status": st.status, "reports": len(reasons),
                    "reasons": sorted({r.strip() for r in reasons if r.strip()})})
    return out


def moderate(db: Session, statement_id: str, action: str) -> dict[str, Any]:
    st = _locked(db, statement_id)
    if st is None:
        raise NotFound(NOT_FOUND)
    if action not in ("takedown", "restore"):
        raise BadRequest("action must be takedown or restore")
    if st.status == "withdrawn":
        raise Conflict("the writer withdrew this statement")
    if action == "takedown":
        if st.status != "taken_down":
            st.prior_status = st.prior_status if st.status == "hidden" else st.status
            st.status = "taken_down"
    else:
        if st.status not in ("hidden", "taken_down"):
            raise Conflict("only a hidden or taken down statement can be restored")
        for r in db.scalars(select(FolkloreReport).where(FolkloreReport.statement_id == st.id,
                                                         FolkloreReport.resolved_at.is_(None))):
            r.resolved_at = utcnow()
        # back to where it was; whether it still meets the bar is for the next batch run
        st.status, st.prior_status = st.prior_status or "pending", ""
    notify(db, st.submitter_id, "folklore.status",
           "A moderator took down your folklore statement" if action == "takedown"
           else "A moderator restored your folklore statement", "", {"statement_id": st.id})
    db.flush()
    return {"id": st.id, "status": st.status}
