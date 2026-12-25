"""Replicate This: replication challenges on a post, paper or registry record, and reproducibility badges."""
from __future__ import annotations

import re

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.models import User
from agora.core.notify import notify

from . import contact
from . import service as mp
from .models import ReplicationChallenge, ReplicationResult

SUBJECT_KINDS = {"post", "paper", "registry"}
OUTCOMES = {"replicated", "partially", "not_replicated"}
_HASH = re.compile(r"^(sha256:)?[0-9a-fA-F]{64}$")
BADGE = "reproducible"
MIN_AGREEING = 2  # one person agreeing is never a replication
OPEN_PER_DAY = 5
RESULTS_PER_DAY = 10


def _counts(db: Session, ids: list[str]) -> dict[str, dict[str, int]]:
    """{challenge id: {results, agreeing}}. `agreeing` counts only reports that say "replicated" from people who are
    not the owner, were independent of the owner when they reported, and are not banned."""
    out = {i: {"results": 0, "agreeing": 0} for i in ids}
    if not ids:
        return out
    rows = db.execute(
        select(ReplicationResult.challenge_id, ReplicationResult.outcome, ReplicationResult.independent,
               func.count(func.distinct(ReplicationResult.user_id)))
        .join(User, User.id == ReplicationResult.user_id)
        .join(ReplicationChallenge, ReplicationChallenge.id == ReplicationResult.challenge_id)
        .where(ReplicationResult.challenge_id.in_(ids), User.status != "banned",
               ReplicationResult.user_id != ReplicationChallenge.owner_id)
        .group_by(ReplicationResult.challenge_id, ReplicationResult.outcome, ReplicationResult.independent)).all()
    for cid, outcome, independent, n in rows:
        out[cid]["results"] += n
        if outcome == "replicated" and independent:
            out[cid]["agreeing"] += n
    return out


def _badges(c: ReplicationChallenge, counts: dict[str, dict[str, int]]) -> list[str]:
    return [BADGE] if counts[c.id]["agreeing"] >= max(MIN_AGREEING, c.required_agreeing) else []


def views(db: Session, rows: list[ReplicationChallenge], viewer_id: str) -> list[dict]:
    counts = _counts(db, [c.id for c in rows])
    names = contact.shown_to(db, viewer_id, [c.owner_id for c in rows])
    reported = set(db.scalars(select(ReplicationResult.challenge_id).where(
        ReplicationResult.user_id == viewer_id, ReplicationResult.challenge_id.in_([c.id for c in rows]))))
    return [{"id": c.id, "subject_kind": c.subject_kind, "subject_id": c.subject_id, "owner_id": c.owner_id,
             "owner_name": names[c.owner_id], "title": c.title, "description": c.description, "code_url": c.code_url,
             "data_url": c.data_url, "required_agreeing": max(MIN_AGREEING, c.required_agreeing), "status": c.status,
             "created_at": c.created_at, "badges": _badges(c, counts), **counts[c.id], "mine": c.owner_id == viewer_id,
             "reported_by_me": c.id in reported}
            for c in rows if c.owner_id in names]


def open_challenge(db: Session, owner_id: str, subject_kind: str, subject_id: str, title: str, description: str = "",
                   code_url: str = "", data_url: str = "", required_agreeing: int = 2) -> ReplicationChallenge:
    if subject_kind not in SUBJECT_KINDS:
        raise BadRequest("subject_kind must be one of " + ", ".join(sorted(SUBJECT_KINDS)))
    subject_id = subject_id.strip()
    if not title.strip() or not subject_id:
        raise BadRequest("title and subject_id required")
    for url in (code_url, data_url):
        if url and not url.startswith(("https://", "http://")):
            raise BadRequest("links must be http(s)")
    mp.check_text(title, description, subject_id)
    contact.limit(db, owner_id, "challenge", OPEN_PER_DAY, "new challenges")
    if db.execute(select(ReplicationChallenge.id).where(
            ReplicationChallenge.owner_id == owner_id, ReplicationChallenge.subject_kind == subject_kind,
            ReplicationChallenge.subject_id == subject_id, ReplicationChallenge.status == "open").limit(1)).first():
        raise Conflict("you already have an open challenge for this")
    c = ReplicationChallenge(subject_kind=subject_kind, subject_id=subject_id, owner_id=owner_id, title=title.strip(),
                             description=description.strip(), code_url=code_url, data_url=data_url,
                             required_agreeing=max(MIN_AGREEING, min(required_agreeing, 10)))
    db.add(c)
    db.flush()
    return c


def get(db: Session, challenge_id: str, viewer_id: str) -> ReplicationChallenge:
    c = db.get(ReplicationChallenge, challenge_id)
    if c is None or contact.one_shown(db, viewer_id, c.owner_id) is None:
        raise NotFound("challenge not found")
    return c


def detail(db: Session, challenge_id: str, viewer_id: str) -> dict:
    return {**views(db, [get(db, challenge_id, viewer_id)], viewer_id)[0], "results": results(db, challenge_id, viewer_id)}


def list_open(db: Session, viewer_id: str, mine: bool = False, limit: int = 50, offset: int = 0) -> list[dict]:
    """Open challenges; with `mine`, everything I opened or reported on, closed ones included."""
    q = select(ReplicationChallenge)
    if mine:
        q = q.where((ReplicationChallenge.owner_id == viewer_id) | ReplicationChallenge.id.in_(
            select(ReplicationResult.challenge_id).where(ReplicationResult.user_id == viewer_id)))
    else:
        q = q.where(ReplicationChallenge.status == "open",
                    ReplicationChallenge.owner_id.not_in(contact.mod().blocked_ids(db, viewer_id)))
    q = q.order_by(ReplicationChallenge.created_at.desc(), ReplicationChallenge.id)
    return contact.visible_page(lambda at, n: list(db.scalars(q.limit(n).offset(at))),
                                lambda rows: views(db, rows, viewer_id), limit, offset)


def _independent(db: Session, user_id: str, owner_id: str) -> bool:
    """No shared co-authors with the owner. Claimed (unverified) papers count here on purpose: they can only take
    independence away, never grant anything. "Cannot check" is not independent."""
    from agora.modules.matching import api as matching

    return matching.coauthor_conflict(db, user_id, [owner_id], "the author") is None


def submit_result(db: Session, challenge_id: str, user_id: str, outcome: str, report: str = "",
                  artifact_hashes: list[str] | None = None) -> ReplicationResult:
    c = get(db, challenge_id, user_id)
    if c.owner_id == user_id:
        raise Forbidden("authors cannot replicate their own work")
    if c.status != "open":
        raise Conflict("challenge closed")
    if outcome not in OUTCOMES:
        raise BadRequest("outcome must be one of " + ", ".join(sorted(OUTCOMES)))
    hashes = [h.strip() for h in artifact_hashes or [] if h.strip()]
    if any(not _HASH.match(h) for h in hashes):
        raise BadRequest("artifact hashes must be SHA-256 hex digests")
    mp.check_text(report)
    contact.limit(db, user_id, "result", RESULTS_PER_DAY, "replication reports")
    r = ReplicationResult(challenge_id=c.id, user_id=user_id, outcome=outcome, report=report.strip(),
                          independent=_independent(db, user_id, c.owner_id),
                          artifact_hashes=[h.lower().removeprefix("sha256:") for h in hashes])
    try:
        with db.begin_nested():  # one report per person, also when two are sent at once
            db.add(r)
            db.flush()
    except IntegrityError as exc:
        raise Conflict("you already submitted a result") from exc
    notify(db, c.owner_id, "missingpiece.replication_result", "Someone reported on your replication challenge",
           "Open it to read the report.", {"challenge_id": c.id, "result_id": r.id, "actor_id": user_id})
    return r


def results(db: Session, challenge_id: str, viewer_id: str) -> list[dict]:
    rows = db.execute(select(ReplicationResult).where(ReplicationResult.challenge_id == challenge_id)
                      .order_by(ReplicationResult.created_at, ReplicationResult.id).limit(200)).scalars().all()
    names = contact.shown_to(db, viewer_id, [r.user_id for r in rows])
    return [{"id": r.id, "user_id": r.user_id, "display_name": names[r.user_id], "outcome": r.outcome, "report": r.report,
             "artifact_hashes": r.artifact_hashes, "owner_response": r.owner_response, "independent": r.independent,
             "created_at": r.created_at} for r in rows if r.user_id in names]


def respond_to_result(db: Session, result_id: str, owner_id: str, response: str) -> ReplicationResult:
    r = db.get(ReplicationResult, result_id)
    c = db.get(ReplicationChallenge, r.challenge_id) if r else None
    if r is None or c is None or c.owner_id != owner_id:
        raise NotFound("result not found")
    response = response.strip()
    if not response:
        raise BadRequest("write a response")
    mp.check_text(response)
    first, r.owner_response = not r.owner_response, response
    db.flush()
    if first and contact.mod().may_reach(db, owner_id, r.user_id):  # an edited answer does not ring again
        notify(db, r.user_id, "missingpiece.replication_response", "The author responded to your replication",
               "Open the challenge to read it.", {"challenge_id": c.id, "result_id": r.id, "actor_id": owner_id})
    return r


def close_challenge(db: Session, challenge_id: str, owner_id: str) -> ReplicationChallenge:
    c = get(db, challenge_id, owner_id)
    if c.owner_id != owner_id:
        raise NotFound("challenge not found")
    c.status = "closed"
    db.flush()
    return c


def subject_badges(db: Session, subject_kind: str, subject_id: str) -> list[str]:
    cs = list(db.execute(select(ReplicationChallenge).where(ReplicationChallenge.subject_kind == subject_kind,
                                                            ReplicationChallenge.subject_id == subject_id)).scalars())
    counts = _counts(db, [c.id for c in cs])
    return [BADGE] if any(_badges(c, counts) for c in cs) else []
