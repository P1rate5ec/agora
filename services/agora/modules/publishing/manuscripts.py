"""Manuscripts: write, versions, moving between draft and ready, deleting a draft, withdrawing a posted paper.
Authors: authors.py. Deposits: deposits.py. What people see: views.py."""
from __future__ import annotations

from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from agora.core import events, groups
from agora.core.errors import BadRequest, Conflict, Forbidden
from agora.core.ids import utcnow

from .common import (
    authors_of,
    clean,
    clean_list,
    get_manuscript,
    is_author,
    limit,
    locked,
    require_author,
    require_group_member,
    sha256_text,
    tell_authors,
)
from .models import (
    PubAuthor,
    PubBadge,
    PubDeposit,
    PubFigure,
    PubInvitation,
    PubManuscript,
    PubSubmission,
    PubVersion,
)

FORMATS = ("markdown", "latex")
OPEN = ("draft", "ready")  # still private to the group: everything can change
VERSIONABLE = ("draft", "ready", "preprint_posted")
POSTED = ("preprint_posted", "under_review", "reviewed", "accepted", "published")
ACTIVE_SUBMISSION = ("selected", "revise", "accepted")
MAX_CONTENT = 2_000_000
# Persisted event fields (core.events minimizes everything else). makingof reads preprint milestones from event_log,
# so they are kept beyond the default retention; a DOI is public once a preprint is posted.
events.register_persisted_fields("publishing.preprint_posted", ("manuscript_id", "doi", "group_id"), retain_days=None)
events.register_persisted_fields("publishing.review_submitted", ("manuscript_id", "review_id", "doi", "group_id"))
events.register_persisted_fields("publishing.journal_decision", ("submission_id", "journal_id", "decision"))
events.register_persisted_fields("publishing.article_published", ("submission_id", "doi", "journal_id"))
LICENSES = {"CC-BY-4.0": "cc-by-4.0", "CC0-1.0": "cc-zero", "CC-BY-SA-4.0": "cc-by-sa-4.0", "CC-BY-NC-4.0": "cc-by-nc-4.0"}


def _fields(**f: Any) -> dict[str, Any]:
    """The given metadata fields, checked and trimmed. Fields that are None are left out."""
    out: dict[str, Any] = {}
    if f.get("title") is not None:
        out["title"] = clean(f["title"], 500, "title", required=True)
    if f.get("abstract") is not None:
        out["abstract"] = clean(f["abstract"], 20_000, "abstract")
    if f.get("license") is not None:
        if f["license"] not in LICENSES:
            raise BadRequest(f"license must be one of {', '.join(LICENSES)}")
        out["license"] = f["license"]
    if f.get("fmt") is not None:
        if f["fmt"] not in FORMATS:
            raise BadRequest("format must be markdown or latex")
        out["fmt"] = f["fmt"]
    for key, count, length in (("keywords", 20, 80), ("funding", 20, 300), ("references", 500, 1000)):
        if f.get(key) is not None:
            out[key] = clean_list(f[key], count, length, key)
    return out


def create(db: Session, user_id: str, group_id: str, title: str, abstract: str = "", fmt: str = "markdown",
           keywords: list[str] | None = None, license: str = "CC-BY-4.0", funding: list[str] | None = None,
           references: list[str] | None = None, content: str = "", ledger_subject_id: str | None = None) -> PubManuscript:
    groups.require_member(db, group_id, user_id)
    f = _fields(title=title, abstract=abstract, fmt=fmt, keywords=keywords or [], license=license,
                funding=funding or [], references=references or [])
    limit(db, user_id, "create", 60)
    ms = PubManuscript(group_id=group_id, created_by=user_id, ledger_subject_id=ledger_subject_id, **f)
    db.add(ms)
    db.flush()
    if content.strip():
        add_version(db, ms.id, user_id, content, "initial draft")
    return ms


def back_to_draft(db: Session, ms: PubManuscript, by: str) -> None:
    """The text, details or author list changed: what the authors confirmed is no longer what would be posted."""
    if _busy_deposit(db, ms.id):
        raise Conflict("this manuscript is being sent to an archive right now; wait until that is done")
    had = [a for a in authors_of(db, ms.id) if a.confirmed_at is not None]
    for a in had:
        a.confirmed_at = a.confirmed_version_id = None
    # Files prepared for another archive hold the earlier text and details: they must not be reported as posted any more.
    for d in db.scalars(select(PubDeposit).where(PubDeposit.manuscript_id == ms.id, PubDeposit.status == "package_prepared")):
        d.status = "cancelled"
    if ms.status == "ready":
        ms.status = "draft"
        if had:
            tell_authors(db, ms, "reopened", "A manuscript changed after you confirmed it",
                         f"\"{ms.title[:120]}\" is a draft again. You will be asked to confirm the new text.", but=by)


def update_meta(db: Session, ms: PubManuscript, user_id: str, **fields: Any) -> PubManuscript:
    require_group_member(db, ms, user_id)
    ms = locked(db, ms)
    if ms.status not in OPEN:
        raise Conflict("metadata is frozen once a preprint is posted; add a new version instead")
    changed = {k: v for k, v in _fields(**fields).items() if getattr(ms, k) != v}
    if changed:
        for k, v in changed.items():
            setattr(ms, k, v)
        back_to_draft(db, ms, user_id)
    db.flush()
    return ms


def active_submission(db: Session, manuscript_id: str) -> PubSubmission | None:
    return db.scalars(select(PubSubmission).where(PubSubmission.manuscript_id == manuscript_id,
                                                  PubSubmission.status.in_(ACTIVE_SUBMISSION)).limit(1)).first()


def _busy_deposit(db: Session, ms_id: str, *more: str) -> bool:
    return db.scalar(select(PubDeposit.id).where(PubDeposit.manuscript_id == ms_id,
                                                 PubDeposit.status.in_(("sending", *more))).limit(1)) is not None


def add_version(db: Session, manuscript_id: str, user_id: str, content: str, note: str = "",
                revision: bool = False) -> PubVersion:
    """A new version. Saving the same text again returns the newest version instead of making a copy. While a review
    round runs the text under review must not change; `revision` is for `rounds.start_revision` only."""
    ms = get_manuscript(db, manuscript_id)
    require_group_member(db, ms, user_id)
    ms = locked(db, ms)
    if not revision and ms.status not in VERSIONABLE:
        raise Conflict({"under_review": "reviewers are reading this text; close the review round first",
                        "reviewed": "submit a revision instead"}.get(ms.status, "the text can no longer change"))
    content = content.replace("\x00", "")
    if not content.strip():
        raise BadRequest("content required")
    if len(content) > MAX_CONTENT:
        raise BadRequest("content too large")
    last = latest_version(db, ms.id)
    sha = sha256_text(content)
    if last is not None and last.sha256 == sha:
        if revision:
            raise BadRequest("the revised text is the same as the current version")
        return last
    limit(db, user_id, "version", 120)
    n = (db.execute(select(func.max(PubVersion.number)).where(PubVersion.manuscript_id == ms.id)).scalar() or 0) + 1
    v = PubVersion(manuscript_id=ms.id, number=n, content=content, sha256=sha, created_by=user_id,
                   note=clean(note, 500, "note"))
    db.add(v)
    ms.updated_at = utcnow()
    if ms.status in OPEN:
        back_to_draft(db, ms, user_id)
    db.flush()
    return v


def versions(db: Session, manuscript_id: str) -> list[PubVersion]:
    return list(db.execute(select(PubVersion).where(PubVersion.manuscript_id == manuscript_id)
                           .order_by(PubVersion.number)).scalars())


def latest_version(db: Session, manuscript_id: str) -> PubVersion | None:
    return db.scalars(select(PubVersion).where(PubVersion.manuscript_id == manuscript_id)
                      .order_by(PubVersion.number.desc()).limit(1)).first()


def missing_for_ready(db: Session, ms: PubManuscript) -> list[str]:
    out = []
    if latest_version(db, ms.id) is None:
        out.append("text")
    if not ms.abstract.strip():
        out.append("abstract")
    if not authors_of(db, ms.id):
        out.append("authors")
    return out


def mark_ready(db: Session, ms: PubManuscript, user_id: str) -> PubManuscript:
    require_group_member(db, ms, user_id)
    ms = locked(db, ms)
    if ms.status != "draft":
        raise Conflict(f"manuscript is {ms.status}")
    missing = missing_for_ready(db, ms)
    if "text" in missing or "abstract" in missing:
        raise BadRequest("an abstract and at least one version are required")
    if missing:
        raise BadRequest("set the author list first")
    ms.status = "ready"
    db.flush()
    tell_authors(db, ms, "confirm_authorship", "Please confirm a manuscript",
                 f"You are listed as an author of \"{ms.title[:120]}\". Read it, then confirm or step down.")
    return ms


def reopen(db: Session, ms: PubManuscript, user_id: str) -> PubManuscript:
    require_group_member(db, ms, user_id)
    ms = locked(db, ms)
    if ms.status != "ready":
        raise Conflict(f"manuscript is {ms.status}")
    back_to_draft(db, ms, user_id)
    ms.status = "draft"
    db.flush()
    return ms


def may_delete(db: Session, ms: PubManuscript, user_id: str) -> bool:
    return (ms.status in OPEN and (user_id == ms.created_by or is_author(db, ms.id, user_id))
            and not _busy_deposit(db, ms.id, "published"))


def drop(db: Session, ms: PubManuscript) -> None:
    """Remove an unposted manuscript and everything that belongs to it."""
    for model in (PubVersion, PubAuthor, PubDeposit, PubFigure, PubBadge, PubInvitation):
        db.execute(delete(model).where(model.manuscript_id == ms.id))  # type: ignore[attr-defined]
    db.delete(ms)
    db.flush()


def delete_draft(db: Session, ms: PubManuscript, user_id: str) -> None:
    require_group_member(db, ms, user_id)
    ms = locked(db, ms)
    if ms.status not in OPEN:
        raise Conflict("a posted manuscript cannot be deleted; you can withdraw it")
    if user_id != ms.created_by and not is_author(db, ms.id, user_id):
        raise Forbidden("only an author or the person who started this draft can delete it")
    if not may_delete(db, ms, user_id):
        raise Conflict("this draft has a deposit on its way or already posted")
    tell_authors(db, ms, "draft_deleted", "A draft was deleted", f"\"{ms.title[:120]}\" was deleted.", but=user_id)
    drop(db, ms)


def withdraw(db: Session, ms: PubManuscript, user_id: str, reason: str) -> PubManuscript:
    """After posting nothing can be unpublished; the paper is marked as withdrawn, with a public reason."""
    from .rounds import end_open_invitations

    require_author(db, ms, user_id)
    ms = locked(db, ms)
    if ms.status not in POSTED:
        raise Conflict("only a posted manuscript can be withdrawn; delete the draft instead")
    if ms.status == "published":
        raise Conflict("this paper is published in a journal; ask its editors about a retraction")
    ms.withdrawn_reason = clean(reason, 1000, "reason", required=True)
    end_open_invitations(db, ms, "The authors withdrew this paper. You do not need to do anything.", everyone=True)
    sub = active_submission(db, ms.id)
    if sub is not None:
        sub.status = "withdrawn"
    ms.status, ms.withdrawn_at = "withdrawn", utcnow()
    db.flush()
    tell_authors(db, ms, "withdrawn", "A paper was withdrawn", f"\"{ms.title[:120]}\" is now marked as withdrawn.",
                 but=user_id)
    return ms
