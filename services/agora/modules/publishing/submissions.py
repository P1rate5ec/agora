"""A paper in an overlay journal: submitted by an author or picked by an editor, decided with written reasons, agreed to
by every author, published by the editor in chief. Only one journal at a time may consider a paper."""
from __future__ import annotations

from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from agora.core import events
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.notify import notify

from . import clients, doi, manuscripts, review
from . import integrity as integrity_mod
from .authors import listed_on
from .coi import NEUTRAL_SELF, conflict_reason, log_conflict
from .common import (
    author_ids,
    authors_of,
    clean,
    get_manuscript,
    limit,
    lock,
    locked,
    names,
    require_author,
    tell_authors,
)
from .journals import EDITORS, board, require_active, require_board
from .models import PubAuthor, PubDecision, PubJournal, PubManuscript, PubReview, PubSubmission, PubVersion

DECISIONS = {"accept": "accepted", "reject": "rejected", "revise": "revise"}
NOT_POSTED = "only a posted, reviewed preprint can be selected"
POST_FIRST = "the newest version is not posted yet; every author confirms it and one of them posts it first"
NOT_NOW = "this paper cannot be considered right now"


def get(db: Session, journal_id: str, submission_id: str) -> PubSubmission:
    sub = db.get(PubSubmission, submission_id)
    if sub is None or sub.journal_id != journal_id:
        raise NotFound("submission not found")
    return sub


def _hold(db: Session, sub: PubSubmission) -> tuple[PubManuscript, PubSubmission]:
    ms = lock(db, PubManuscript, sub.manuscript_id)
    return ms, lock(db, PubSubmission, sub.id, "submission")


def _recuse(db: Session, ms: PubManuscript, journal_id: str, editor_id: str) -> None:
    reason = conflict_reason(db, editor_id, author_ids(db, ms.id), ms.group_id)
    if reason:
        log_conflict(db, ms.id, editor_id, "editor", reason, journal_id)
        raise Forbidden(f"you must recuse yourself: {NEUTRAL_SELF}")


def _screen(db: Session, ms: PubManuscript, v: PubVersion) -> dict[str, Any]:
    scr = clients.get_screen()
    out = integrity_mod.screen(db, ms, v)  # local, and only against what is public: an editor is outside every group
    out["external"] = {"similarity": scr.similarity_check(v.content), "paper_mill": scr.paper_mill_screen(v.content)}
    out["note"] = ("local checks are advice for the editor; web-wide similarity and paper-mill screening need "
                   "an outside service (see external) and a human decision")
    return out


def _start(db: Session, journal: PubJournal, ms: PubManuscript, by: str, origin: str) -> PubSubmission:
    require_active(journal)
    ms = locked(db, ms)
    if ms.status != "reviewed" or not ms.doi:
        raise Conflict(NOT_POSTED)
    if db.scalar(select(PubReview.id).where(PubReview.manuscript_id == ms.id).limit(1)) is None:
        raise Conflict("no reviews on record")
    v = manuscripts.latest_version(db, ms.id)
    assert v is not None
    if not v.doi:  # what a journal reads, accepts and publishes is a text every author approved and anyone can read
        raise Conflict(POST_FIRST if origin == "author" else NOT_POSTED)
    if manuscripts.active_submission(db, ms.id) is not None:
        raise Conflict(NOT_NOW)
    if db.scalar(select(PubSubmission.id).where(PubSubmission.journal_id == journal.id, PubSubmission.version_id == v.id,
                                                PubSubmission.status == "rejected").limit(1)):
        raise Conflict("this journal already decided on this version")
    sub = PubSubmission(journal_id=journal.id, manuscript_id=ms.id, version_id=v.id, selected_by=by, origin=origin,
                        integrity=_screen(db, ms, v))
    db.add(sub)
    db.flush()
    return sub


def select_preprint(db: Session, journal: PubJournal, editor_id: str, manuscript_id: str) -> PubSubmission:
    require_board(db, journal.id, editor_id)
    ms = db.get(PubManuscript, manuscript_id)
    if ms is None or not ms.doi:  # an unposted manuscript is private: same answer as an unknown one
        raise Conflict(NOT_POSTED)
    _recuse(db, ms, journal.id, editor_id)
    sub = _start(db, journal, ms, editor_id, "editor")
    tell_authors(db, ms, "journal_selected", "A journal is interested in your paper",
                 f"\"{journal.name}\" is considering \"{ms.title[:120]}\". You can withdraw it at any time before it "
                 "is published.", submission_id=sub.id)
    return sub


def submit_by_author(db: Session, journal: PubJournal, ms: PubManuscript, user_id: str) -> PubSubmission:
    require_author(db, ms, user_id)
    limit(db, user_id, "submit", 20, 86400)
    sub = _start(db, journal, ms, user_id, "author")
    tell_authors(db, ms, "journal_submitted", "Your paper was sent to a journal",
                 f"\"{ms.title[:120]}\" was sent to \"{journal.name}\".", but=user_id, submission_id=sub.id)
    _tell_editors(db, journal, sub, "submission_new", "A new paper to consider", f"\"{ms.title[:120]}\"")
    return sub


def _tell_editors(db: Session, journal: PubJournal, sub: PubSubmission, kind: str, title: str, body: str,
                  roles: tuple[str, ...] = EDITORS) -> None:
    for m in board(db, journal.id):
        if m.role in roles:
            notify(db, m.user_id, f"publishing.{kind}", title, body, {"journal_id": journal.id, "submission_id": sub.id})


def candidates(db: Session, journal: PubJournal, editor_id: str) -> list[dict[str, Any]]:
    """Posted and reviewed preprints no journal is considering. Everything shown is on the public record."""
    require_board(db, journal.id, editor_id)
    busy = select(PubSubmission.manuscript_id).where(PubSubmission.status.in_(manuscripts.ACTIVE_SUBMISSION))
    unposted = select(PubVersion.manuscript_id).group_by(PubVersion.manuscript_id).having(  # the newest version has no DOI
        func.max(PubVersion.number) > func.coalesce(func.max(case((PubVersion.doi.is_not(None), PubVersion.number))), 0))
    rows = list(db.scalars(select(PubManuscript).where(PubManuscript.status == "reviewed", PubManuscript.doi.is_not(None),
                                                       PubManuscript.id.not_in(busy), PubManuscript.id.not_in(unposted))
                           .order_by(PubManuscript.updated_at.desc()).limit(50)))
    return [{"id": m.id, "title": m.title, "abstract": m.abstract[:1500], "doi": m.doi, "is_test": doi.is_test(m.doi),
             "keywords": m.keywords, "authors": [a.name for a in authors_of(db, m.id)]} for m in rows]


def decide(db: Session, journal: PubJournal, editor_id: str, submission_id: str, decision: str, reasoning: str) -> PubDecision:
    if require_board(db, journal.id, editor_id).role not in EDITORS:
        raise Forbidden("only the editor in chief or a handling editor decides")
    ms, sub = _hold(db, get(db, journal.id, submission_id))
    if decision not in DECISIONS:
        raise BadRequest("decision must be accept, reject or revise")
    reasoning = clean(reasoning, 5000, "reasoning")
    if len(reasoning) < 20:
        raise BadRequest("recorded reasoning is required (at least a sentence)")
    _recuse(db, ms, journal.id, editor_id)
    require_active(journal)
    if sub.status != "selected" and not (sub.status == "revise" and decision == "reject"):
        raise Conflict("the authors have not sent a revised version yet" if sub.status == "revise"
                       else f"submission is {sub.status}")
    d = PubDecision(submission_id=sub.id, editor_id=editor_id, decision=decision, reasoning=reasoning)
    db.add(d)
    sub.status = DECISIONS[decision]
    if decision == "accept":
        ms.status = "accepted"
    db.flush()
    words = {"accept": "accepted your paper. Every author now has to agree before it is published",
             "reject": "decided not to publish your paper", "revise": "asks you to revise your paper"}[decision]
    tell_authors(db, ms, "journal_decision", "A journal decided", f"\"{journal.name}\" {words}: \"{ms.title[:120]}\".",
                 submission_id=sub.id)
    events.publish(db, "publishing.journal_decision", {"submission_id": sub.id, "journal_id": journal.id,
                                                       "decision": decision})
    return d


def resubmit(db: Session, journal: PubJournal, submission_id: str, user_id: str) -> PubSubmission:
    """After "revise": put the newest reviewed version in front of the editors."""
    ms, sub = _hold(db, get(db, journal.id, submission_id))
    require_author(db, ms, user_id)
    require_active(journal)
    if sub.status != "revise":
        raise Conflict(f"submission is {sub.status}")
    v = manuscripts.latest_version(db, ms.id)
    if v is None or v.id == sub.version_id:
        raise Conflict("submit a revision of the paper first")
    if ms.status != "reviewed":
        raise Conflict("close the review round on your revision first")
    if not v.doi:
        raise Conflict(POST_FIRST)
    sub.version_id, sub.status, sub.integrity = v.id, "selected", _screen(db, ms, v)
    db.flush()
    _tell_editors(db, journal, sub, "submission_revised", "A revised paper is back", f"\"{ms.title[:120]}\"")
    return sub


def withdraw(db: Session, journal: PubJournal, submission_id: str, user_id: str) -> PubSubmission:
    ms, sub = _hold(db, get(db, journal.id, submission_id))
    require_author(db, ms, user_id)
    if sub.status not in manuscripts.ACTIVE_SUBMISSION:
        raise Conflict(f"submission is {sub.status}")
    if ms.status == "accepted":
        ms.status = "reviewed"
    sub.status = "withdrawn"
    db.flush()
    _tell_editors(db, journal, sub, "submission_withdrawn", "A paper was withdrawn", f"\"{ms.title[:120]}\"")
    tell_authors(db, ms, "journal_withdrawn", "Your paper was withdrawn from a journal",
                 f"\"{ms.title[:120]}\" is no longer with \"{journal.name}\".", but=user_id, submission_id=sub.id)
    return sub


def _printed(db: Session, sub: PubSubmission) -> list[PubAuthor]:
    """The authors of the version this journal has."""
    authors = authors_of(db, sub.manuscript_id)
    return authors if all(a.user_id for a in authors) else listed_on(db, authors, db.get(PubVersion, sub.version_id))


def _agreed(db: Session, sub: PubSubmission) -> list[tuple[str, bool]]:
    """(name, agreed) per author. A deleted account cannot be asked; the others agree for the paper."""
    return [(a.name, not a.user_id or a.consent_submission_id == sub.id) for a in _printed(db, sub)]


def consent_to_publish(db: Session, sub: PubSubmission, user_id: str) -> None:
    ms, sub = _hold(db, sub)
    a = next((x for x in authors_of(db, ms.id) if x.user_id == user_id), None)
    if a is None:
        raise Forbidden("only a listed author can consent")
    if sub.status != "accepted":
        raise Conflict("there is nothing to agree to: the journal has not accepted this paper")
    if a.consent_submission_id == sub.id:
        return
    a.journal_consent, a.consent_submission_id = True, sub.id
    db.flush()
    journal = db.get(PubJournal, sub.journal_id)
    if journal is not None and all(ok for _, ok in _agreed(db, sub)):
        _tell_editors(db, journal, sub, "submission_ready", "A paper is ready to publish",
                      f"Every author of \"{ms.title[:120]}\" agreed.", roles=("editor_in_chief",))


def publish_article(db: Session, journal: PubJournal, editor_id: str, submission_id: str) -> PubSubmission:
    if require_board(db, journal.id, editor_id).role != "editor_in_chief":
        raise Forbidden("only the editor in chief publishes")
    require_active(journal)
    ms, sub = _hold(db, get(db, journal.id, submission_id))
    if sub.status != "accepted":
        raise Conflict("submission is not accepted")
    _recuse(db, ms, journal.id, editor_id)
    if not all(ok for _, ok in _agreed(db, sub)):
        raise Conflict("every author must consent to journal publication")
    sub.status, sub.published_at, ms.status = "published", utcnow(), "published"
    doi.request(db, "article", sub)
    db.flush()
    tell_authors(db, ms, "article_published", "Your paper is published", f"\"{ms.title[:120]}\" is now in \"{journal.name}\".",
                 submission_id=sub.id)
    events.publish(db, "publishing.article_published", {"submission_id": sub.id, "doi": sub.doi, "journal_id": journal.id})
    return sub


# ---- views ----

def _base(s: PubSubmission, title: str, journal_name: str) -> dict[str, Any]:
    return {"id": s.id, "journal_id": s.journal_id, "journal_name": journal_name, "manuscript_id": s.manuscript_id,
            "manuscript_title": title, "status": s.status, "origin": s.origin, "doi": s.doi, "doi_status": s.doi_status,
            "is_test": doi.is_test(s.doi), "created_at": s.created_at.isoformat(),
            "published_at": s.published_at.isoformat() if s.published_at else None}


def _decisions(db: Session, sub_id: str) -> list[dict[str, Any]]:
    ds = list(db.scalars(select(PubDecision).where(PubDecision.submission_id == sub_id).order_by(PubDecision.created_at)))
    called = names(db, {d.editor_id for d in ds})
    return [{"editor_id": d.editor_id, "editor_name": called.get(d.editor_id, "Former member"), "decision": d.decision,
             "reasoning": d.reasoning, "date": d.created_at.date().isoformat()} for d in ds]


def submission_view(db: Session, s: PubSubmission, for_editor: bool = True, viewer_id: str = "") -> dict[str, Any]:
    """Authors see everything but the screening report, which is advice for the editor. `i_agreed`: the viewer's own yes."""
    ms, j = get_manuscript(db, s.manuscript_id), db.get(PubJournal, s.journal_id)
    return {**_base(s, ms.title, j.name if j else ""), "decisions": _decisions(db, s.id),
            "consents": [{"name": n, "agreed": ok} for n, ok in _agreed(db, s)],
            "i_agreed": bool(viewer_id) and any(a.user_id == viewer_id and a.consent_submission_id == s.id for a in authors_of(db, s.manuscript_id)),
            **({"integrity": s.integrity} if for_editor else {})}


def list_for_board(db: Session, journal: PubJournal, user_id: str) -> list[dict[str, Any]]:
    require_board(db, journal.id, user_id)
    rows = db.execute(select(PubSubmission, PubManuscript.title).join(PubManuscript, PubManuscript.id == PubSubmission.manuscript_id)
                      .where(PubSubmission.journal_id == journal.id).order_by(PubSubmission.created_at.desc()).limit(200)).all()
    return [_base(s, t, journal.name) for s, t in rows]


def list_for_manuscript(db: Session, ms: PubManuscript, viewer_id: str = "") -> list[dict[str, Any]]:
    rows = db.scalars(select(PubSubmission).where(PubSubmission.manuscript_id == ms.id)
                      .order_by(PubSubmission.created_at.desc()).limit(50))
    return [submission_view(db, s, for_editor=False, viewer_id=viewer_id) for s in rows]


def desk_view(db: Session, journal: PubJournal, submission_id: str, editor_id: str) -> dict[str, Any]:
    """What an editor needs to decide: the version in question, every review of it and the screening report."""
    me = require_board(db, journal.id, editor_id)
    sub = get(db, journal.id, submission_id)
    ms = get_manuscript(db, sub.manuscript_id)
    _recuse(db, ms, journal.id, editor_id)
    v = db.get(PubVersion, sub.version_id)
    if v is not None and sub.integrity.get("rules") != integrity_mod.RULES:
        sub.integrity = _screen(db, ms, v)
    ok = journal.status == "active"
    can = []
    if ok and me.role in EDITORS and sub.status in ("selected", "revise"):
        can.append("decide")
    if ok and me.role == "editor_in_chief" and sub.status == "accepted" and all(x for _, x in _agreed(db, sub)):
        can.append("publish")
    return {**submission_view(db, sub), "can": can,
            "paper": {"manuscript_id": ms.id, "title": ms.title, "abstract": ms.abstract, "format": ms.fmt, "doi": ms.doi, "license": ms.license,
                      "authors": [a.name for a in _printed(db, sub)], "version": v.number if v else None,
                      "content": v.content if v else "", "references": ms.references},
            "reviews": review.views(db, review.reviews_of(db, ms.id), editor_id)}


def articles(db: Session, journal: PubJournal) -> list[dict[str, Any]]:
    rows = db.execute(select(PubSubmission, PubManuscript).join(PubManuscript, PubManuscript.id == PubSubmission.manuscript_id)
                      .where(PubSubmission.journal_id == journal.id, PubSubmission.status == "published")
                      .order_by(PubSubmission.published_at.desc()).limit(200)).all()
    return [{**_base(s, m.title, journal.name), "abstract": m.abstract[:600],
             "authors": [a.name for a in _printed(db, s)]} for s, m in rows]

