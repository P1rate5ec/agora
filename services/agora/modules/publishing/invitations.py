"""Finding and inviting reviewers, and the reviewer's own answer.

What the group may know: the person who invited someone knows that they did, so they see the names they invited. Nobody
in the group is told who accepted, declined or wrote an anonymous review; the group sees how many reviews are in and
whether anyone is still working on one. Aliases are given when a review comes in, never in the order of inviting."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, Conflict, NotFound
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify

from .coi import NEUTRAL_INVITE, NEUTRAL_SELF, conflict_reason, log_conflict
from .common import author_ids, check_words, clean, limit, lock, locked, names, optional, require_group_member
from .manuscripts import active_submission, latest_version
from .models import PubInvitation, PubManuscript, PubReview, PubVersion

REVIEWABLE = ("preprint_posted", "under_review", "reviewed")
WORKING = ("invited", "accepted")
MAX_PER_ROUND = 12


def suggest_reviewers(db: Session, ms: PubManuscript, user_id: str, limit_to: int = 10) -> dict[str, Any]:
    """People whose work fits the paper and who have no conflict. Those left out are only counted, never named."""
    require_group_member(db, ms, user_id)
    limit(db, user_id, "suggest", 60)
    authors = author_ids(db, ms.id)
    asked = set(db.scalars(select(PubInvitation.reviewer_id).where(PubInvitation.manuscript_id == ms.id,
                                                                   PubInvitation.invited_by == user_id)))
    text = " ".join([ms.title, ms.abstract, *ms.keywords])

    def search() -> tuple[list[dict[str, Any]], dict[str, set[str]]]:
        from agora.modules.matching import api as matching

        hits = matching.search_people(db, text, exclude_user_ids=authors | asked | {user_id}, limit=limit_to * 3,
                                      viewer_id=user_id)
        ids = {h["user_id"] for h in hits} | authors
        return hits, {i: set(matching.fields_of(db, i)) for i in ids}

    hits, fields = optional(search, ([], {}))
    ours: set[str] = set().union(*(fields.get(a, set()) for a in authors)) if authors else set()
    shown = _cards(db, {h["user_id"] for h in hits}, user_id)
    out: list[dict[str, Any]] = []
    excluded = 0
    for h in hits:
        if len(out) >= limit_to:
            break
        uid = h["user_id"]
        if uid not in shown or conflict_reason(db, uid, authors, ms.group_id):
            excluded += 1
            continue
        theirs = fields.get(uid, set())
        out.append({"user_id": uid, "display_name": shown[uid], "score": h.get("score"), "why": h.get("why"),
                    "other_field": bool(theirs and ours and not (theirs & ours))})
    return {"candidates": out, "excluded_count": excluded}


def _cards(db: Session, ids: set[str], viewer_id: str) -> dict[str, str]:
    from agora.modules.profile import api as profile

    return profile.visible_names(db, ids, viewer_id)


def invite(db: Session, ms: PubManuscript, inviter_id: str, reviewer_id: str, due_days: int = 21, why: str = "") -> PubInvitation:
    from agora.modules.moderation import api as moderation

    require_group_member(db, ms, inviter_id)
    ms = locked(db, ms)
    if ms.status not in REVIEWABLE:
        raise Conflict("post a preprint before inviting reviewers")
    if active_submission(db, ms.id) is not None:
        raise Conflict("a journal is considering this paper; withdraw it there before starting another review")
    why = clean(why, 500, "note")
    check_words(why)
    limit(db, inviter_id, "invite", 30, 86400)
    if reviewer_id in author_ids(db, ms.id):
        raise Conflict("authors cannot review their own paper")
    u = db.get(User, reviewer_id)
    if u is None or u.is_agent or not moderation.can_request(db, inviter_id, reviewer_id)[0]:
        raise Conflict(NEUTRAL_INVITE)
    reason = conflict_reason(db, reviewer_id, author_ids(db, ms.id), ms.group_id)
    if reason:
        log_conflict(db, ms.id, reviewer_id, "reviewer", reason)
        raise Conflict(NEUTRAL_INVITE)
    now, v = utcnow(), latest_version(db, ms.id)
    due = now + timedelta(days=max(3, min(due_days, 120)))
    rows = list(db.scalars(select(PubInvitation).where(PubInvitation.manuscript_id == ms.id, PubInvitation.round == ms.round)))
    old = next((i for i in rows if i.reviewer_id == reviewer_id), None)
    if old is not None:
        if old.status in ("withdrawn", "expired"):  # ask again
            old.status, old.withdraw_requested, old.due_at, old.why = "invited", False, due, why
            old.reminders, old.invited_by, old.version_id = 0, inviter_id, v.id if v else None
        elif old.invited_by == inviter_id and not old.reinvited:
            raise Conflict("you already invited this person")
        else:  # someone else asked them, or they were asked again after a revision: nothing to do, and not said here
            return old
        inv = old
    else:
        if len(rows) >= MAX_PER_ROUND:
            raise Conflict(f"at most {MAX_PER_ROUND} reviewers can be invited in one round")
        inv = PubInvitation(manuscript_id=ms.id, reviewer_id=reviewer_id, invited_by=inviter_id, round=ms.round,
                            version_id=v.id if v else None, why=why, due_at=due)
        db.add(inv)
    ms.status = "under_review"
    db.flush()
    notify(db, reviewer_id, "publishing.review_invitation", "Invitation to review a preprint",
           f"You were invited to review \"{ms.title[:120]}\". You can decline without giving a reason.",
           {"invitation_id": inv.id, "manuscript_id": ms.id})
    return inv


def withdraw_invitation(db: Session, ms: PubManuscript, user_id: str, reviewer_id: str) -> None:
    """Take back an invitation nobody answered yet. The answer is the same whether or not it was still open: anything
    else would tell the authors whether this person had accepted."""
    require_group_member(db, ms, user_id)
    rows = list(db.scalars(select(PubInvitation).where(
        PubInvitation.manuscript_id == ms.id, PubInvitation.reviewer_id == reviewer_id,
        PubInvitation.invited_by == user_id).with_for_update()))
    if not rows:
        raise NotFound("invitation not found")
    for inv in rows:
        inv.withdraw_requested = True
        if inv.status == "invited":
            inv.status = "withdrawn"
    db.flush()


def round_view(db: Session, ms: PubManuscript, viewer_id: str) -> dict[str, Any]:
    """For the group: the people this viewer invited themselves (by name, in alphabetical order, without what they
    answered), how many reviews are in, and whether anybody is still working on one."""
    require_group_member(db, ms, viewer_id)
    rows = list(db.scalars(select(PubInvitation).where(PubInvitation.manuscript_id == ms.id)))
    now = [i for i in rows if i.round == ms.round]
    mine = {i.reviewer_id: i.withdraw_requested for i in rows if i.invited_by == viewer_id and i.reviewer_id and not i.reinvited}
    called = names(db, set(mine))
    reviews = db.scalar(select(func.count()).select_from(PubReview).where(PubReview.manuscript_id == ms.id,
                                                                          PubReview.round == ms.round)) or 0
    return {"round": ms.round, "invited": len(now), "reviews_in": reviews,
            "waiting": any(i.status in WORKING for i in now),
            "invited_by_me": sorted(({"user_id": u, "display_name": called.get(u, ""), "withdrawn": w}
                                     for u, w in mine.items()), key=lambda x: str(x["display_name"]).lower())}


# ---- the reviewer's side ----

def own(db: Session, inv_id: str, user_id: str, for_update: bool = False) -> PubInvitation:
    inv = db.get(PubInvitation, inv_id)
    if inv is None or inv.reviewer_id != user_id:
        raise NotFound("invitation not found")
    return lock(db, PubInvitation, inv_id, "invitation") if for_update else inv


def respond(db: Session, inv_id: str, user_id: str, accept: bool, anonymous: bool = False) -> PubInvitation:
    """Accept (choosing whether to stay anonymous), decline, or step down after accepting. A reviewer who was
    anonymous in an earlier round stays anonymous: showing the name now would also unmask the earlier review."""
    ms = lock(db, PubManuscript, own(db, inv_id, user_id).manuscript_id)  # manuscript first, as everywhere
    inv = own(db, inv_id, user_id, for_update=True)
    if inv.status not in (WORKING if not accept else ("invited",)):
        raise Conflict(f"invitation is {inv.status}")
    if accept:
        reason = conflict_reason(db, user_id, author_ids(db, ms.id), ms.group_id)
        if reason:
            log_conflict(db, ms.id, user_id, "reviewer", reason)
            raise Conflict(NEUTRAL_SELF)
        if inv.round != ms.round or ms.status != "under_review":
            raise Conflict("this review round is over")
        inv.anonymous = inv.anonymous or bool(anonymous)
    inv.status = "accepted" if accept else "declined"
    if not accept:
        inv.draft = None
    db.flush()
    return inv


def mine(db: Session, user_id: str) -> list[dict[str, Any]]:
    rows = list(db.scalars(select(PubInvitation).where(PubInvitation.reviewer_id == user_id)
                           .order_by(PubInvitation.created_at.desc()).limit(200)))
    ids = {i.manuscript_id for i in rows}
    titles = {i: t for i, t in db.execute(select(PubManuscript.id, PubManuscript.title).where(PubManuscript.id.in_(ids)))} if ids else {}
    return [invitation_view(i, titles.get(i.manuscript_id, "")) for i in rows]


def invitation_view(inv: PubInvitation, title: str) -> dict[str, Any]:
    """The reviewer's own view."""
    return {"id": inv.id, "manuscript_id": inv.manuscript_id, "round": inv.round, "status": inv.status,
            "anonymous": inv.anonymous, "due_at": inv.due_at.isoformat() if inv.due_at else None,
            "manuscript_title": title, "reviewer_id": inv.reviewer_id, "has_draft": bool(inv.draft),
            "created_at": inv.created_at.isoformat()}


def review_copy(db: Session, inv: PubInvitation) -> dict[str, Any]:
    """The text to review: the version this round is about, only for someone who accepted."""
    if inv.status not in ("accepted", "submitted"):
        raise NotFound("accept the invitation first")
    ms = db.get(PubManuscript, inv.manuscript_id)
    if ms is None:
        raise NotFound("manuscript not found")
    v = (db.get(PubVersion, inv.version_id) if inv.version_id else None) or latest_version(db, ms.id)
    return {"title": ms.title, "abstract": ms.abstract, "format": ms.fmt, "doi": (v.doi if v else None) or ms.doi,
            "round": inv.round, "version": v.number if v else None, "content": v.content if v else "",
            "references": ms.references, "keywords": ms.keywords}


def save_draft(db: Session, inv_id: str, user_id: str, draft: dict[str, Any]) -> None:
    inv = own(db, inv_id, user_id, for_update=True)
    if inv.status != "accepted":
        raise BadRequest("there is no open review to save")
    inv.draft = draft
    db.flush()
