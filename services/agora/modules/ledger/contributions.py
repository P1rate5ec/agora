"""Append-only contribution ledger: log, confirm / dispute, correct, retract, summarise."""
from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core import events, groups
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.notify import notify

from .models import LedgerContribution, LedgerReview
from .people import names

KINDS = ["idea", "data", "code", "writing", "analysis", "review", "funding", "supervision", "other"]
VERDICTS = ("confirm", "dispute")
MAX_LINKS = 20


def _utc(at: datetime) -> str:
    return (at if at.tzinfo else at.replace(tzinfo=UTC)).astimezone(UTC).isoformat()


def _clean_list(items: list[str] | None, limit: int = MAX_LINKS) -> list[str]:
    return [str(i)[:500] for i in (items or [])][:limit]


def check_links(links: list[str]) -> list[str]:
    """What a member types: web addresses only, so a link in the ledger can never run anything."""
    out = [link.strip() for link in links if link.strip()]
    if len(out) > MAX_LINKS:
        raise BadRequest(f"at most {MAX_LINKS} links for one entry")
    for link in out:
        try:
            parts = urlsplit(link)
        except ValueError:
            parts = None
        if parts is None or parts.scheme not in ("http", "https") or not parts.hostname or len(link) > 500:
            raise BadRequest("links must be web addresses starting with http:// or https:// (at most 500 characters)")
    return out


def _locked(db: Session, contribution_id: str) -> LedgerContribution | None:
    q = select(LedgerContribution).where(LedgerContribution.id == contribution_id)
    if db.get_bind().dialect.name == "postgresql":
        q = q.with_for_update()
    return db.execute(q).scalar_one_or_none()


def _replaced(db: Session, contribution_id: str) -> bool:
    return db.scalar(select(LedgerContribution.id).where(LedgerContribution.corrects_id == contribution_id).limit(1)) is not None \
        or db.scalar(select(LedgerReview.id).where(LedgerReview.contribution_id == contribution_id,
                                                   LedgerReview.verdict == "retract")) is not None


def log_contribution(db: Session, group_id: str, subject_id: str, user_id: str, kind: str, description: str,
                     links: list[str] | None = None, hashes: list[str] | None = None, on: date | None = None,
                     corrects_id: str | None = None, credit_roles: list[str] | None = None,
                     system: bool = False) -> LedgerContribution:
    """`system`: written by another Agora feature as part of its own flow, which an archived group does not stop."""
    from .agreements import writable

    if system:
        groups.require_member(db, group_id, user_id)
    else:
        writable(db, group_id, user_id)
    if kind not in KINDS:
        raise BadRequest(f"kind must be one of {', '.join(KINDS)}")
    if not subject_id.strip():
        raise BadRequest("say which project or paper this belongs to")
    if on and on > utcnow().date() + timedelta(days=1):  # a day of slack for time zones ahead of UTC
        raise BadRequest("the date of a contribution cannot be in the future")
    if corrects_id:
        old = _locked(db, corrects_id)
        if old is None or old.group_id != group_id:
            raise NotFound("entry to correct not found")
        if old.user_id != user_id:
            raise BadRequest("only the author of an entry can correct it")
        if _replaced(db, old.id):
            raise Conflict("this entry was already corrected or taken back; correct the newest one")
    if credit_roles:
        from .credit import CREDIT_ROLES

        bad = [r for r in credit_roles if r not in CREDIT_ROLES]
        if bad:
            raise BadRequest(f"unknown CRediT role: {bad[0][:80]}")
    c = LedgerContribution(group_id=group_id, subject_id=subject_id.strip()[:128], user_id=user_id, kind=kind,
                           description=description[:4000], links=_clean_list(links), hashes=_clean_list(hashes),
                           credit_roles=list(dict.fromkeys(credit_roles or [])), on=on or utcnow().date(), corrects_id=corrects_id)
    db.add(c)
    db.flush()
    if corrects_id:
        for uid in {r.user_id for r in _reviews(db, [corrects_id])[corrects_id]}:
            notify(db, uid, "ledger.contribution_corrected", "An entry you checked was corrected",
                   "Please check the corrected entry; your earlier answer does not carry over.",
                   {"group_id": group_id, "contribution_id": c.id})
    events.publish(db, "ledger.contribution_logged", {"contribution_id": c.id, "group_id": group_id,
                                                     "subject_id": c.subject_id, "user_id": user_id, "kind": kind})
    return c


def _entry(db: Session, contribution_id: str, user_id: str) -> LedgerContribution:
    """Locked. Someone outside the group gets the same answer for an unknown id as for a real one."""
    c = _locked(db, contribution_id)
    if c is None or not groups.is_member(db, c.group_id, user_id):
        raise NotFound("entry not found")
    from .agreements import writable

    writable(db, c.group_id, user_id)
    return c


def _put_review(db: Session, c: LedgerContribution, user_id: str, verdict: str, note: str) -> LedgerReview:
    q = select(LedgerReview).where(LedgerReview.contribution_id == c.id, LedgerReview.user_id == user_id)
    r = db.execute(q).scalar_one_or_none()
    if r is None:
        r = LedgerReview(contribution_id=c.id, user_id=user_id, verdict=verdict, note=note[:1000])
        try:
            with db.begin_nested():
                db.add(r)
                db.flush()
            return r
        except IntegrityError:
            r = db.execute(q).scalar_one()
    if r.verdict == verdict:
        raise Conflict("you already gave this answer")
    r.verdict, r.note, r.created_at = verdict, note[:1000], utcnow()
    db.flush()
    return r


def review(db: Session, contribution_id: str, user_id: str, verdict: str, note: str = "") -> LedgerReview:
    """Confirm or dispute someone else's entry. A member may change their answer (a dispute that was settled)."""
    c = _entry(db, contribution_id, user_id)
    if verdict not in VERDICTS:
        raise BadRequest("verdict must be confirm or dispute")
    if c.user_id == user_id:
        raise BadRequest("you cannot review your own entry")
    if _replaced(db, c.id):
        raise Conflict("this entry was corrected or taken back; check the newest one")
    r = _put_review(db, c, user_id, verdict, note)
    if verdict == "dispute":
        notify(db, c.user_id, "ledger.contribution_disputed", "Someone questions an entry of yours",
               "Open the contribution ledger to read why. You can correct the entry or take it back.",
               {"group_id": c.group_id, "contribution_id": c.id})
        events.publish(db, "ledger.contribution_disputed", {"contribution_id": c.id, "group_id": c.group_id, "by": user_id})
    return r


def retract(db: Session, contribution_id: str, user_id: str, note: str = "") -> None:
    """The author takes an entry back. It stays visible as taken back and no longer counts for credit."""
    c = _entry(db, contribution_id, user_id)
    if c.user_id != user_id:
        raise Forbidden("only the author of an entry can take it back")
    if _replaced(db, c.id):
        raise Conflict("this entry was already corrected or taken back")
    _put_review(db, c, user_id, "retract", note)
    events.publish(db, "ledger.contribution_retracted", {"contribution_id": c.id, "group_id": c.group_id})


def _reviews(db: Session, ids: list[str]) -> dict[str, list[LedgerReview]]:
    out: dict[str, list[LedgerReview]] = defaultdict(list)
    for i in range(0, len(ids), 500):
        for r in db.execute(select(LedgerReview).where(LedgerReview.contribution_id.in_(ids[i:i + 500]))
                            .order_by(LedgerReview.created_at)).scalars():
            out[r.contribution_id].append(r)
    return out


def entries(db: Session, group_id: str, subject_id: str | None = None, user_id: str | None = None,
            viewer_id: str | None = None) -> list[dict[str, Any]]:
    """Oldest first. `status`: unconfirmed | confirmed | disputed | superseded (corrected, or taken back when
    `retracted`). With `viewer_id` (a member, checked by the caller) also names, reviews with notes, and own answer."""
    stmt = select(LedgerContribution).where(LedgerContribution.group_id == group_id)
    if subject_id:
        stmt = stmt.where(LedgerContribution.subject_id == subject_id)
    if user_id:
        stmt = stmt.where(LedgerContribution.user_id == user_id)
    rows = list(db.execute(stmt.order_by(LedgerContribution.on, LedgerContribution.created_at)).scalars())
    # superseded = referenced by a correction (look across the group, not just the filtered rows)
    corrected = {old: new for new, old in db.execute(select(LedgerContribution.id, LedgerContribution.corrects_id).where(
        LedgerContribution.group_id == group_id, LedgerContribution.corrects_id.is_not(None))).all()}
    revs = _reviews(db, [r.id for r in rows])
    who = names(db, {r.user_id for r in rows} | {x.user_id for v in revs.values() for x in v}) if viewer_id else {}
    out = []
    for r in rows:
        mine = revs.get(r.id, [])
        confirms = sum(1 for x in mine if x.verdict == "confirm")
        disputes = sum(1 for x in mine if x.verdict == "dispute")
        retracted = any(x.verdict == "retract" for x in mine)
        status = "disputed" if disputes and disputes >= confirms else ("confirmed" if confirms else "unconfirmed")
        if r.id in corrected or retracted:
            status = "superseded"
        e = {"id": r.id, "group_id": r.group_id, "subject_id": r.subject_id, "user_id": r.user_id, "kind": r.kind,
             "description": r.description, "links": r.links, "hashes": r.hashes, "credit_roles": r.credit_roles,
             # `date` is what the author states; `logged_at` is when Agora wrote it down, which nobody can choose.
             "date": r.on.isoformat(), "logged_at": _utc(r.created_at), "corrects_id": r.corrects_id, "corrected_by": corrected.get(r.id),
             "retracted": retracted, "status": status, "confirmations": confirms, "disputes": disputes}
        if viewer_id:
            e["name"] = who.get(r.user_id, "")
            e["reviews"] = [{"user_id": x.user_id, "name": who.get(x.user_id, ""), "verdict": x.verdict, "note": x.note,
                             "at": x.created_at.isoformat()} for x in mine]
            e["my_verdict"] = next((x.verdict for x in mine if x.user_id == viewer_id), None)
            e["mine"] = r.user_id == viewer_id
        out.append(e)
    return out


def summary(db: Session, group_id: str, subject_id: str | None = None) -> dict[str, Any]:
    live = [e for e in entries(db, group_id, subject_id) if e["status"] != "superseded"]
    by_subject: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    by_person: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for e in live:
        by_subject[e["subject_id"]][e["kind"]] += 1
        by_person[e["user_id"]][e["kind"]] += 1
    return {"entries": len(live), "disputed": sum(1 for e in live if e["status"] == "disputed"),
            "unconfirmed": sum(1 for e in live if e["status"] == "unconfirmed"),
            "per_subject": {k: dict(v) for k, v in by_subject.items()},
            "per_person": {k: dict(v) for k, v in by_person.items()}, "people": names(db, by_person)}


def subjects(db: Session, group_id: str, viewer_id: str) -> list[dict[str, Any]]:
    """The projects and papers this group has logged work for, most recent first, with a readable label."""
    out: dict[str, dict[str, Any]] = {}
    for e in entries(db, group_id):
        s = out.setdefault(e["subject_id"], {"subject_id": e["subject_id"], "entries": 0, "unconfirmed": 0, "disputed": 0,
                                             "last_date": e["date"]})
        s["last_date"] = max(s["last_date"], e["date"])
        if e["status"] != "superseded":
            s["entries"] += 1
            if e["status"] in ("unconfirmed", "disputed"):
                s[e["status"]] += 1
    for s in out.values():
        s["label"] = _label(db, s["subject_id"], viewer_id)
    return sorted(out.values(), key=lambda s: s["last_date"], reverse=True)


def _label(db: Session, subject_id: str, viewer_id: str) -> str:
    """A registered item's title when the subject is one the viewer may see; otherwise what the group typed."""
    if " " in subject_id or len(subject_id) < 20:
        return subject_id
    try:
        from agora.modules.ipregistry import api as ip

        rec = ip.get_record(db, subject_id, viewer_id)
    except Exception:  # noqa: BLE001 - module off, or no such item: the id is all we have
        rec = None
    return (rec or {}).get("title") or subject_id
