"""Review rounds: closing one, revising the paper for the next, reminders and expiry."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import Conflict
from agora.core.ids import utcnow
from agora.core.notify import notify

from . import doi, manuscripts
from .coi import conflict_reason
from .common import author_ids, aware, locked, require_group_member, tell_authors
from .models import PubInvitation, PubManuscript, PubReview

EXPIRE_AFTER = timedelta(days=14)  # an invitation nobody answered lapses this long after its due date


def end_open_invitations(db: Session, ms: PubManuscript, message: str, everyone: bool = False) -> None:
    """Take back unanswered invitations; with `everyone` also release reviewers who had accepted."""
    want = ("invited", "accepted") if everyone else ("invited",)
    for inv in db.scalars(select(PubInvitation).where(PubInvitation.manuscript_id == ms.id, PubInvitation.status.in_(want))):
        inv.status, inv.draft = "withdrawn", None if everyone else inv.draft
        if inv.reviewer_id:
            notify(db, inv.reviewer_id, "publishing.review_over", "A review is no longer needed",
                   f"\"{ms.title[:120]}\": {message}", {"invitation_id": inv.id})
    db.flush()


def close_round(db: Session, ms: PubManuscript, user_id: str) -> PubManuscript:
    """End the round. Reviewers who accepted may still send theirs until a revision starts, so a round cannot be
    closed to keep an unwelcome review out. Without any review the manuscript goes back to where it was."""
    require_group_member(db, ms, user_id)
    ms = locked(db, ms)
    if ms.status != "under_review":
        raise Conflict(f"manuscript is {ms.status}")
    has = db.scalar(select(PubReview.id).where(PubReview.manuscript_id == ms.id).limit(1)) is not None
    ms.status = "reviewed" if has else "preprint_posted"
    end_open_invitations(db, ms, "the authors closed the review round before you answered.")
    if has:
        doi.release_reviews(db, ms.id)
    db.flush()
    tell_authors(db, ms, "round_closed", "The review round is closed", f"\"{ms.title[:120]}\"", but=user_id)
    return ms


def start_revision(db: Session, ms: PubManuscript, user_id: str, content: str, note: str = "") -> PubManuscript:
    """Authors revise after a round: new version, round + 1, earlier reviewers are asked again."""
    from agora.modules.moderation import api as moderation

    require_group_member(db, ms, user_id)
    ms = locked(db, ms)
    if ms.status != "reviewed":
        raise Conflict("close the review round first")
    sub = manuscripts.active_submission(db, ms.id)
    if sub is not None and sub.status != "revise":
        raise Conflict("a journal is considering this version; withdraw it there before revising")
    v = manuscripts.add_version(db, ms.id, user_id, content, note or f"revision after round {ms.round}", revision=True)
    prev = list(db.scalars(select(PubInvitation).where(
        PubInvitation.manuscript_id == ms.id, PubInvitation.round == ms.round,
        PubInvitation.status.in_(("accepted", "submitted")))))
    ms.round += 1
    ms.status = "under_review"
    authors = author_ids(db, ms.id)
    for p in prev:
        if p.status == "accepted":  # never sent: that round is over
            p.status, p.draft = "withdrawn", None
        # anyone who left, was banned or is in conflict now is left out without a word
        if not p.reviewer_id or not moderation.is_reachable(db, p.reviewer_id) or conflict_reason(db, p.reviewer_id, authors, ms.group_id):
            continue
        inv = PubInvitation(manuscript_id=ms.id, reviewer_id=p.reviewer_id, invited_by=p.invited_by, round=ms.round,
                            anonymous=p.anonymous, alias=p.alias, version_id=v.id, reinvited=True,
                            due_at=utcnow() + timedelta(days=21))
        db.add(inv)
        db.flush()
        notify(db, p.reviewer_id, "publishing.review_invitation", "A revised preprint to review",
               f"The authors revised \"{ms.title[:120]}\". Would you look at it again?",
               {"manuscript_id": ms.id, "invitation_id": inv.id})
    db.flush()
    return ms


def send_reminders(db: Session, now: datetime | None = None, lead_days: int = 3, max_reminders: int = 3) -> int:
    """Daily job: let unanswered invitations lapse, and remind reviewers whose review is due within `lead_days` or
    overdue (at most `max_reminders` times, never people who cannot be reached or whose round is over)."""
    from agora.modules.moderation import api as moderation

    now = now or utcnow()
    sent = 0
    rows = db.execute(select(PubInvitation, PubManuscript).join(PubManuscript, PubManuscript.id == PubInvitation.manuscript_id)
                      .where(PubInvitation.status.in_(("invited", "accepted")), PubInvitation.due_at.is_not(None),
                             PubInvitation.due_at <= now + timedelta(days=lead_days)).limit(2000)).all()
    reachable = moderation.reachable_ids(db, {i.reviewer_id for i, _ in rows if i.reviewer_id})
    for inv, ms in rows:
        due = aware(inv.due_at)
        assert due is not None
        if inv.status == "invited" and now - due > EXPIRE_AFTER:
            inv.status = "expired"
            continue
        if (inv.reminders >= max_reminders or inv.reviewer_id not in reachable or ms.status != "under_review"
                or inv.round != ms.round):
            continue
        inv.reminders += 1
        sent += 1
        late = due < now
        notify(db, inv.reviewer_id, "publishing.review_reminder", "Review reminder",
               f"Your {'answer to an invitation' if inv.status == 'invited' else 'review'} on \"{ms.title[:120]}\" is "
               f"{'overdue' if late else 'due soon'}.", {"invitation_id": inv.id})
    db.flush()
    return sent
