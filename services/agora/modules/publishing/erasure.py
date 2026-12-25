"""Account deletion, and what a person's own data export contains."""
from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from agora.core import groups

from . import manuscripts
from .common import author_ids, canonical_sha, lock
from .journals import remove_board_member
from .models import (
    PubAuthor,
    PubBadge,
    PubBoardMember,
    PubCoiLog,
    PubDecision,
    PubDeposit,
    PubFigure,
    PubInvitation,
    PubJournal,
    PubManuscript,
    PubResponse,
    PubReview,
    PubSubmission,
    PubVersion,
)


def delete_user_data(db: Session, user_id: str) -> None:
    """Unposted: the person comes off the author list (the others confirm again), and a draft nobody else can reach is
    removed. Posted papers, sent reviews and editors' decisions are part of the scholarly record: the printed author
    name and the text stay, every link to the account goes. Unfinished reviews and invitations are removed."""
    listed = list(db.scalars(select(PubAuthor).where(PubAuthor.user_id == user_id)))
    touched = {a.manuscript_id for a in listed} | set(db.scalars(select(PubManuscript.id).where(PubManuscript.created_by == user_id)))
    touched |= set(db.scalars(select(PubVersion.manuscript_id).where(PubVersion.created_by == user_id)))
    for a in listed:
        ms = lock(db, PubManuscript, a.manuscript_id)
        if ms.status in manuscripts.OPEN and not _on_its_way(db, ms.id):
            db.delete(a)
            db.flush()
            manuscripts.back_to_draft(db, ms, user_id)
        else:
            a.user_id, a.orcid_consent = "", False
    for inv in list(db.scalars(select(PubInvitation).where(PubInvitation.reviewer_id == user_id))):
        if inv.status == "submitted":
            inv.reviewer_id, inv.draft, inv.why = "", None, ""
        else:
            db.delete(inv)
    for b in list(db.scalars(select(PubBoardMember).where(PubBoardMember.user_id == user_id))):
        j = db.get(PubJournal, b.journal_id)
        if j is not None:
            remove_board_member(db, j, user_id)
    for model, col in ((PubManuscript, "created_by"), (PubVersion, "created_by"), (PubDeposit, "by_user"),
                       (PubInvitation, "invited_by"), (PubReview, "reviewer_id"), (PubResponse, "author_id"),
                       (PubJournal, "created_by"), (PubSubmission, "selected_by"), (PubDecision, "editor_id"),
                       (PubFigure, "uploaded_by")):
        m: Any = model
        db.execute(update(m).where(getattr(m, col) == user_id).values({col: ""}).execution_options(synchronize_session="fetch"))
    db.execute(delete(PubCoiLog).where(PubCoiLog.user_id == user_id))
    for d in db.scalars(select(PubDeposit).where(PubDeposit.manuscript_id.in_(touched))):
        d.orcid_results = [r for r in d.orcid_results or [] if r.get("user_id") != user_id]
    for badge in db.scalars(select(PubBadge).where(PubBadge.manuscript_id.in_(touched))):  # rows from before 2026-12-25
        if (badge.evidence or {}).get("claimed_by") == user_id:
            badge.evidence = {k: v for k, v in badge.evidence.items() if k != "claimed_by"}
            badge.evidence_sha256, badge.seal_id = canonical_sha(badge.evidence), None
    db.flush()
    for mid in touched:
        ms = db.get(PubManuscript, mid)
        if ms is None or ms.status not in manuscripts.OPEN or _on_its_way(db, mid):
            continue
        others = set(groups.member_ids(db, ms.group_id, humans_only=True)) - {user_id}
        if not others and not author_ids(db, mid) - {user_id}:
            manuscripts.drop(db, ms)
    db.flush()


def _on_its_way(db: Session, manuscript_id: str) -> bool:
    return db.scalar(select(PubDeposit.id).where(PubDeposit.manuscript_id == manuscript_id,
                                                 PubDeposit.status == "sending").limit(1)) is not None


def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    """The member's own part in every table. Manuscript texts they wrote are included; reviews by others are not."""
    from .views import manuscript_view

    mine = set(db.scalars(select(PubAuthor.manuscript_id).where(PubAuthor.user_id == user_id)))
    mine |= set(db.scalars(select(PubManuscript.id).where(PubManuscript.created_by == user_id)))
    rows = db.scalars(select(PubManuscript).where(PubManuscript.id.in_(mine))) if mine else []
    reviews = db.scalars(select(PubReview).where(PubReview.reviewer_id == user_id))
    invs = db.scalars(select(PubInvitation).where(PubInvitation.reviewer_id == user_id))
    replies = db.scalars(select(PubResponse).where(PubResponse.author_id == user_id))
    texts = db.scalars(select(PubVersion).where(PubVersion.created_by == user_id))
    boards = db.scalars(select(PubBoardMember).where(PubBoardMember.user_id == user_id))
    decisions = db.scalars(select(PubDecision).where(PubDecision.editor_id == user_id))
    figures = db.scalars(select(PubFigure).where(PubFigure.uploaded_by == user_id))
    sent = db.scalars(select(PubDeposit).where(PubDeposit.by_user == user_id))
    asked = db.scalars(select(PubInvitation).where(PubInvitation.invited_by == user_id, PubInvitation.reinvited.is_(False)))
    return {
        "manuscripts": [manuscript_view(db, m) for m in rows],
        "versions_written": [{"manuscript_id": v.manuscript_id, "number": v.number, "note": v.note, "content": v.content}
                             for v in texts],
        "reviews_written": [{"id": r.id, "manuscript_id": r.manuscript_id, "recommendation": r.recommendation,
                             "signed": r.signed, "doi": r.doi, "summary": r.summary, "strengths": r.strengths,
                             "weaknesses": r.weaknesses, "comments": r.comments} for r in reviews],
        "invitations": [{"id": i.id, "manuscript_id": i.manuscript_id, "status": i.status, "anonymous": i.anonymous,
                         "draft": i.draft} for i in invs],
        "invitations_sent": [{"manuscript_id": i.manuscript_id, "note": i.why} for i in asked],
        "author_responses": [{"review_id": x.review_id, "text": x.text} for x in replies],
        "deposits_made": [{"manuscript_id": d.manuscript_id, "target": d.target, "status": d.status, "doi": d.doi} for d in sent],
        "figures": [{"manuscript_id": f.manuscript_id, "filename": f.filename, "sha256": f.sha256} for f in figures],
        "journal_boards": [{"journal_id": b.journal_id, "role": b.role, "accepted": b.accepted_at is not None} for b in boards],
        "journal_decisions": [{"submission_id": d.submission_id, "decision": d.decision, "reasoning": d.reasoning} for d in decisions],
    }
