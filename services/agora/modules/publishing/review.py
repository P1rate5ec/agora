"""Open peer review: writing a review, who sees it, and the authors' replies. Invitations: invitations.py; rounds:
rounds.py; conflicts of interest: coi.py."""
from __future__ import annotations

from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import events, groups
from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.models import User
from agora.core.notify import notify

from . import clients, doi
from .coi import conflict_reason  # noqa: F401 (part of this file's published names)
from .common import (
    author_ids,
    canonical_sha,
    check_words,
    clean,
    get_manuscript,
    is_author,
    limit,
    lock,
    names,
    require_author,
    require_reader,
    seal,
)
from .invitations import own
from .models import PubInvitation, PubManuscript, PubResponse, PubReview
from .rounds import send_reminders  # noqa: F401 (agora/jobs.py runs it under this name)

RECOMMENDATIONS = ("accept", "minor", "major", "reject")
PARTS = ("summary", "strengths", "weaknesses", "comments")
MAX_PART = 20_000
OPEN_FOR_REVIEWS = ("under_review", "reviewed", "preprint_posted")  # a late review still counts until a revision starts


def _alias(db: Session, inv: PubInvitation) -> str:
    """The same reviewer keeps the same alias over the rounds; a new one is numbered by when reviews came in."""
    before = db.scalars(select(PubReview).where(PubReview.manuscript_id == inv.manuscript_id,
                                                PubReview.reviewer_id == inv.reviewer_id).limit(1)).first()
    if before is not None:
        old = db.get(PubInvitation, before.invitation_id)
        if old is not None and old.alias:
            return old.alias
    n = len(set(db.scalars(select(PubInvitation.alias).where(PubInvitation.manuscript_id == inv.manuscript_id,
                                                             PubInvitation.status == "submitted", PubInvitation.alias != ""))))
    return f"Reviewer {n + 1}"


def submit(db: Session, inv_id: str, user_id: str, recommendation: str, summary: str = "", strengths: str = "",
           weaknesses: str = "", comments: str = "", signed: bool = True, orcid_credit: bool = False) -> PubReview:
    ms = lock(db, PubManuscript, own(db, inv_id, user_id).manuscript_id)
    inv = own(db, inv_id, user_id, for_update=True)
    if inv.status != "accepted":
        raise Conflict("accept the invitation first" if inv.status == "invited" else f"invitation is {inv.status}")
    if inv.round != ms.round or ms.status not in OPEN_FOR_REVIEWS:
        raise Conflict("this review round is over")
    if is_author(db, ms.id, user_id) or groups.is_member(db, ms.group_id, user_id):
        raise Conflict("you joined the authors' group, so you can no longer review this paper")
    if recommendation not in RECOMMENDATIONS:
        raise BadRequest(f"recommendation must be one of {', '.join(RECOMMENDATIONS)}")
    text = {k: clean(t, MAX_PART, k) for k, t in zip(PARTS, (summary, strengths, weaknesses, comments), strict=True)}
    if not (text["summary"] or text["comments"]):
        raise BadRequest("a review needs a summary or comments")
    check_words(*text.values())
    signed = bool(signed) and not inv.anonymous  # chosen anonymity can only be kept, never undone
    if orcid_credit and not signed:
        raise BadRequest("an anonymous review cannot be credited on your public ORCID record: that would show it is yours")
    inv.anonymous, inv.alias, inv.draft = not signed, _alias(db, inv), None
    r = PubReview(invitation_id=inv.id, manuscript_id=ms.id, reviewer_id=user_id, round=inv.round,
                  recommendation=recommendation, signed=signed, orcid_credit=orcid_credit, **text)
    db.add(r)
    inv.status = "submitted"
    db.flush()
    body = {"manuscript_id": ms.id, "round": inv.round, "recommendation": recommendation, **text}
    r.seal_id = seal(db, user_id, canonical_sha(body), "peer_review", {"manuscript_id": ms.id, "review_id": r.id})
    doi.request(db, "review", r)
    if ms.status == "preprint_posted":  # the round was closed without any review; now there is one
        ms.status = "reviewed"
    if ms.status == "reviewed":  # sent after the round was closed
        doi.release_reviews(db, ms.id)
    r.orcid_credit = orcid_credit and _credit(db, r, ms)
    for uid in author_ids(db, ms.id):  # deliberately no reviewer identity in the notification
        notify(db, uid, "publishing.review_submitted", "A review was submitted", f"New review on \"{ms.title[:120]}\".",
               {"manuscript_id": ms.id, "review_id": r.id})
    # `reviewer_id` only for a signed review, for the reviewer's own reputation; it is not in the persisted fields.
    events.publish(db, "publishing.review_submitted", {
        "manuscript_id": ms.id, "review_id": r.id, "doi": r.doi, "group_id": ms.group_id,
        **({"reviewer_id": user_id} if signed else {})})
    return r


def _credit(db: Session, r: PubReview, ms: PubManuscript) -> bool:
    u, orcid = db.get(User, r.reviewer_id), clients.get_orcid()
    if orcid is None or u is None or not u.orcid or not r.doi:
        return False
    try:
        orcid.add_peer_review(u.orcid, {"doi": r.doi, "reviewed_doi": ms.doi, "role": "reviewer"})
    except (clients.ClientError, httpx.HTTPError):
        return False
    return True


def round_is_over(ms: PubManuscript, r: PubReview) -> bool:
    return r.round < ms.round or ms.status in ("reviewed", "accepted", "published", "withdrawn")


def review_view(db: Session, r: PubReview, viewer_id: str, people: dict[str, str] | None = None,
                responses: list[PubResponse] | None = None) -> dict[str, Any]:
    """Anonymous reviewer ids are visible only to the reviewer themselves, in every route. Only the day is shown:
    an exact time would help to work out who wrote it."""
    mine = bool(viewer_id) and r.reviewer_id == viewer_id
    if responses is None:
        responses = list(db.scalars(select(PubResponse).where(PubResponse.review_id == r.id).order_by(PubResponse.created_at)))
    if people is None:
        people = names(db, {r.reviewer_id, *(x.author_id for x in responses)})
    out: dict[str, Any] = {
        "id": r.id, "manuscript_id": r.manuscript_id, "round": r.round, "recommendation": r.recommendation,
        "summary": r.summary, "strengths": r.strengths, "weaknesses": r.weaknesses, "comments": r.comments,
        "signed": r.signed, "doi": r.doi, "doi_status": r.doi_status, "seal_id": r.seal_id, "mine": mine,
        "date": r.created_at.date().isoformat(), "orcid_credit": r.orcid_credit if mine else None,
        "responses": [{"id": x.id, "author_id": x.author_id, "author_name": people.get(x.author_id, "Former member"),
                       "text": x.text, "date": x.created_at.date().isoformat()} for x in responses],
    }
    if r.signed or mine:
        out["reviewer_id"] = r.reviewer_id or None
        out["reviewer_name"] = people.get(r.reviewer_id, "Former member")
    if not r.signed:
        inv = db.get(PubInvitation, r.invitation_id)
        out["reviewer_alias"] = (inv.alias if inv else "") or "Reviewer"
    return out


def views(db: Session, rows: list[PubReview], viewer_id: str) -> list[dict[str, Any]]:
    ids = [r.id for r in rows]
    answers: dict[str, list[PubResponse]] = {i: [] for i in ids}
    for x in db.scalars(select(PubResponse).where(PubResponse.review_id.in_(ids)).order_by(PubResponse.created_at)) if ids else []:
        answers[x.review_id].append(x)
    people = names(db, {r.reviewer_id for r in rows} | {x.author_id for v in answers.values() for x in v})
    return [review_view(db, r, viewer_id, people, answers[r.id]) for r in rows]


def reviews_of(db: Session, ms_id: str) -> list[PubReview]:
    return list(db.scalars(select(PubReview).where(PubReview.manuscript_id == ms_id).order_by(PubReview.round, PubReview.created_at)))


def list_reviews(db: Session, ms: PubManuscript, viewer_id: str) -> list[dict[str, Any]]:
    """The group and the authors see every review. A reviewer sees their own, and the others' only once that round is
    over, so that reviews are written independently. People who declined see nothing."""
    rows = reviews_of(db, ms.id)
    if not (groups.is_member(db, ms.group_id, viewer_id) or is_author(db, ms.id, viewer_id)):
        part = db.scalar(select(PubInvitation.id).where(
            PubInvitation.manuscript_id == ms.id, PubInvitation.reviewer_id == viewer_id,
            PubInvitation.status.in_(("accepted", "submitted"))).limit(1))
        if part is None:
            raise NotFound("manuscript not found")
        rows = [r for r in rows if r.reviewer_id == viewer_id or round_is_over(ms, r)]
    return views(db, rows, viewer_id)


def respond_to_review(db: Session, review_id: str, user_id: str, text: str) -> PubResponse:
    r = db.get(PubReview, review_id)
    if r is None:
        raise NotFound("review not found")
    ms = get_manuscript(db, r.manuscript_id)
    require_reader(db, ms, user_id, "review")
    require_author(db, ms, user_id)
    text = clean(text, 10_000, "response text", required=True)
    check_words(text)
    limit(db, user_id, "reply", 60)
    resp = PubResponse(review_id=r.id, manuscript_id=ms.id, author_id=user_id, text=text)
    db.add(resp)
    db.flush()
    if r.reviewer_id:
        notify(db, r.reviewer_id, "publishing.review_reply", "The authors answered your review",
               f"\"{ms.title[:120]}\"", {"invitation_id": r.invitation_id, "manuscript_id": ms.id})
    return resp
