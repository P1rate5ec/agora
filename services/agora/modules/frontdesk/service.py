"""Desks: opening one (with proof of authorship), settings, helpers, closing, and the public page.
Notes live in notes.py, asking in asking.py, AI in answering.py, the author's queue in queue.py, staff in staffside.py."""
from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agora.core import embeddings
from agora.core.errors import BadRequest, Conflict, Forbidden, NotFound
from agora.core.ids import utcnow
from agora.core.models import User
from agora.core.notify import notify

from .models import Desk, DeskNote, DeskQuestion, DeskStaff
from .provenance import clean_marks

DAY = 86400
MAX_HELPERS = 20
MAX_APPROVE_FIRST = 50
AI_LABEL = "AI answer from this paper's front desk. It is not the author and can be wrong."
APPROVED_LABEL = "Written by AI from the author's notes, checked by the author."
ASSISTED_LABEL = "Written with AI help, approved by the author."
AUTHOR_LABEL = "Answered by the author"
LABELS = {"desk": AI_LABEL, "approved": APPROVED_LABEL, "assisted": ASSISTED_LABEL, "author": AUTHOR_LABEL}
TAKEN = "this paper already has a desk"


def clean_doi(doi: str) -> str:
    return doi.strip().lower().removeprefix("https://doi.org/").removeprefix("doi:")


def paper_key_and_slug(paper: dict[str, Any]) -> tuple[str, str]:
    if paper.get("arxiv_id") and not paper.get("doi"):
        key = f"arxiv:{str(paper['arxiv_id']).lower()}"
    elif paper.get("doi"):
        key = f"doi:{clean_doi(str(paper['doi']))}"
    else:
        raise BadRequest("paper has no DOI or arXiv id")
    if len(key) > 300:
        raise BadRequest("that DOI is too long")
    slug = re.sub(r"[^a-z0-9]+", "-", key.replace(":", "-")).strip("-")[:200]
    return key, slug


def name_of(db: Session, user_id: str) -> str:
    u = db.get(User, user_id)
    return (u.display_name if u else "") or "the author"


def names_of(db: Session, ids: set[str]) -> dict[str, str]:
    if not ids:
        return {}
    return {u.id: u.display_name or "" for u in db.scalars(select(User).where(User.id.in_(ids)))}


def check(text: str, what: str) -> None:
    from agora.modules.moderation import api as mod
    ok, _ = mod.check_text(text)
    if not ok:
        raise BadRequest(f"{what} was not accepted by the content filter")


def allow(db: Session, key: str, action: str, limit: int, seconds: int) -> bool:
    from agora.modules.moderation import api as mod
    return mod.allow_action(db, key, action, limit, seconds)


def ai_ready() -> bool:
    """Can the desk use a model at all? The agents gateway must be running and, in production, a real model set up
    (elsewhere the in-memory fake counts). A pause or an empty budget shows only when a call is made."""
    from agora.core import release
    from agora.core.config import get_settings

    s = get_settings()
    return release.is_running("agents") and (bool(s.anthropic_api_key) or not s.is_production)


# ------------------------------------------------------------------ authorship
def _orcid_key(value: str) -> str:
    return re.sub(r"[^0-9x]", "", value.strip().lower().rsplit("/", 1)[-1])


def verify_authorship(db: Session, user_id: str, paper: dict[str, Any]) -> str:
    """Return "works" | "orcid" | "" (unproven). Only works tied to the member's signed-in ORCID iD count: imported
    works marked `unverified` are a claim anyone can make, and a record without the mark is treated as a claim."""
    dois = {clean_doi(paper.get("doi") or "")}
    if paper.get("arxiv_id"):
        dois.add(f"10.48550/arxiv.{str(paper['arxiv_id']).lower()}")
    dois.discard("")
    from agora.modules.integrations import api as integ
    if any(w.get("unverified", True) is False and clean_doi(w.get("doi") or "") in dois
           for w in integ.works_for(db, user_id)):
        return "works"
    u = db.get(User, user_id)
    orcid = _orcid_key(u.orcid or "") if u else ""
    if len(orcid) == 16 and any(isinstance(a, dict) and _orcid_key(str(a.get("orcid") or "")) == orcid
                                for a in paper.get("authors") or []):
        return "orcid"
    return ""


def create_desk(db: Session, user_id: str, identifier: str, ai_answers: bool = False) -> Desk:
    from agora.modules.integrations import api as integ
    paper = integ.resolve_paper(identifier)
    if not paper or not paper.get("title"):
        raise BadRequest("could not find that paper; check the DOI or arXiv id")
    key, slug = paper_key_and_slug(paper)
    method = verify_authorship(db, user_id, paper)
    old = db.execute(select(Desk).where(Desk.paper_key == key).with_for_update()).scalar_one_or_none()
    if old is not None:
        if old.owner_id == user_id and old.status == "pending_verification" and method:  # "check again" by the owner
            old.verified, old.verification_method, old.status = True, method, "active"
            db.flush()
            return old
        if old.owner_id == user_id and old.status == "pending_verification":
            return old  # still no proof: the desk as it is, not an error
        if old.verified or not method or old.owner_id == user_id:
            raise Conflict(TAKEN if old.owner_id != user_id else "you already opened a desk for this paper")
        _supersede(db, old)
    if db.scalar(select(Desk.id).where(Desk.slug == slug)):  # two DOIs can shorten to one slug ("a.b" and "a-b")
        slug = f"{slug[:190]}-{hashlib.sha256(key.encode()).hexdigest()[:8]}"
    abstract = (paper.get("abstract") or "")[:6000]
    desk = Desk(
        paper_key=key, slug=slug, title=paper["title"][:600], abstract=abstract, authors=paper.get("authors") or [],
        year=paper.get("year"), doi=paper.get("doi"), arxiv_id=paper.get("arxiv_id"), url=(paper.get("url") or "")[:600] or None,
        owner_id=user_id, verified=bool(method), verification_method=method, ai_answers=ai_answers,
        status="active" if method else "pending_verification",
        abstract_embedding=embeddings.embed_one(f"{paper['title']}. {abstract}"),
    )
    try:
        with db.begin_nested():
            db.add(desk)
            db.flush()
    except IntegrityError:  # someone opened it a moment ago
        raise Conflict(TAKEN) from None
    return desk


def _supersede(db: Session, old: Desk) -> None:
    """A proven author opens the desk an unproven claim was holding. The old claim keeps its own notes (never handed
    over) but no longer holds the paper."""
    old.paper_key, old.slug, old.status = f"superseded:{old.id}", f"superseded-{old.id}", "superseded"
    db.flush()
    notify(db, old.owner_id, "frontdesk.desk", "A proven author now runs this paper's desk", old.title[:200], {"desk_id": old.id})


# ------------------------------------------------------------------ who may do what
def get_desk(db: Session, desk_id: str) -> Desk:
    d = db.get(Desk, desk_id)
    if d is None:
        raise NotFound("desk not found")
    return d


def _staff_row(db: Session, desk_id: str, user_id: str) -> DeskStaff | None:
    return db.execute(select(DeskStaff).where(DeskStaff.desk_id == desk_id, DeskStaff.user_id == user_id)).scalar_one_or_none()


def is_staff(db: Session, desk: Desk, user_id: str) -> bool:
    """The owner, or a helper who accepted. A block between the two ends the helping at once (private notes): it is
    asked on every request, never remembered."""
    from agora.modules.moderation import api as mod
    if desk.owner_id == user_id:
        return True
    row = _staff_row(db, desk.id, user_id)
    return row is not None and row.accepted_at is not None and mod.may_reach(db, desk.owner_id, user_id)


def has_part_in(db: Session, desk: Desk, user_id: str) -> bool:
    """Owner or helper, invited or blocked ones too: a moderator with any part in a desk does not decide about it."""
    return desk.owner_id == user_id or _staff_row(db, desk.id, user_id) is not None


def manage(db: Session, desk_id: str, user_id: str, owner_only: bool = False) -> Desk:
    """The desk, if the user runs it. 404 (not 403) for strangers so desks cannot be probed."""
    desk = get_desk(db, desk_id)
    if not is_staff(db, desk, user_id):
        raise NotFound("desk not found")
    if owner_only and desk.owner_id != user_id:
        raise Forbidden("only the desk owner can do this")
    return desk


def staff_ids(db: Session, desk: Desk) -> list[str]:
    """The owner and the helpers who accepted."""
    from agora.modules.moderation import api as mod
    rows = db.scalars(select(DeskStaff.user_id).where(DeskStaff.desk_id == desk.id, DeskStaff.accepted_at.is_not(None)))
    return list(dict.fromkeys([desk.owner_id, *(u for u in rows if mod.may_reach(db, desk.owner_id, u))]))


def lock_desk(db: Session, desk_id: str, share: bool = False) -> Desk:
    """The desk as it is now, held until commit; NotFound once it was closed. Taken before anything is added to a desk,
    so nothing can be added beside its deletion, and a "how many are there" check counts for everyone."""
    db.flush()
    d = db.execute(select(Desk).where(Desk.id == desk_id).with_for_update(read=share)
                   .execution_options(populate_existing=True)).scalar_one_or_none()
    if d is None:
        raise NotFound("desk not found")
    return d


def open_desk(db: Session, *where: Any) -> Desk | None:
    """A desk readers may see and ask: active, and its owner's account is active too."""
    from agora.modules.moderation import api as mod
    d = db.execute(select(Desk).where(Desk.status == "active", *where)).scalar_one_or_none()
    return d if d is not None and mod.is_reachable(db, d.owner_id) else None


# ------------------------------------------------------------------ views
def author_names(d: Desk) -> list[str]:
    return [n for a in d.authors or [] if (n := str((a.get("name") if isinstance(a, dict) else a) or "").strip())]


def public_head(d: Desk, owner_name: str) -> dict[str, Any]:
    return {
        "slug": d.slug, "title": d.title, "authors": author_names(d), "year": d.year, "doi": d.doi, "arxiv_id": d.arxiv_id,
        "url": d.url, "status": d.status, "verified_author": d.verified,
        "desk_owner": {"display_name": owner_name or "the author", "verified": d.verified},
        "ai_label": AI_LABEL, "ai_answers": d.ai_answers and ai_ready(), "allow_anonymous": d.allow_anonymous,
        "accepting_questions": d.status == "active", "away": d.away, "away_message": d.away_message if d.away else "",
    }


def desk_views(db: Session, desks: Sequence[Desk], viewer_id: str = "") -> list[dict[str, Any]]:
    """The desk as its staff see it. An invited helper sees the paper only, until they accept."""
    ids = [d.id for d in desks]
    staff = list(db.scalars(select(DeskStaff).where(DeskStaff.desk_id.in_(ids)).order_by(DeskStaff.id))) if ids else []
    names = names_of(db, {d.owner_id for d in desks} | {s.user_id for s in staff})
    waiting = dict(db.execute(select(DeskQuestion.desk_id, func.count()).where(
        DeskQuestion.desk_id.in_(ids), DeskQuestion.status == "escalated").group_by(DeskQuestion.desk_id)).all()) if ids else {}
    out = []
    for d in desks:
        head = {**public_head(d, names.get(d.owner_id, "")), "id": d.id, "owner_id": d.owner_id, "ai_ready": ai_ready()}
        mine = [s for s in staff if s.desk_id == d.id]
        me = next((s for s in mine if s.user_id == viewer_id), None)
        role = "owner" if viewer_id == d.owner_id else "helper" if me is not None and me.accepted_at else "invited" if me else ""
        if role == "invited":
            out.append({**head, "role": role})
            continue
        out.append({**head, "role": role, "ai_answers_wanted": d.ai_answers, "approve_first": d.approve_first,
                    "approved_count": d.approved_count, "away_message": d.away_message, "digest": d.digest,
                    "verification_method": d.verification_method, "waiting": waiting.get(d.id, 0),
                    "staff": [{"user_id": s.user_id, "display_name": names.get(s.user_id, ""), "accepted": s.accepted_at is not None}
                              for s in mine]})
    return out


def desk_view(db: Session, d: Desk, viewer_id: str = "") -> dict[str, Any]:
    return desk_views(db, [d], viewer_id)[0]


def my_desks(db: Session, user_id: str) -> list[dict[str, Any]]:
    from agora.modules.moderation import api as mod
    helping = select(DeskStaff.desk_id).where(DeskStaff.user_id == user_id)
    owners = [o for o in db.scalars(select(Desk.owner_id).where(Desk.id.in_(helping)).distinct()) if mod.may_reach(db, o, user_id)]
    rows = db.scalars(select(Desk).where((Desk.owner_id == user_id) | (Desk.id.in_(helping) & Desk.owner_id.in_(owners)))
                      .order_by(Desk.created_at.desc(), Desk.id).limit(200))
    return desk_views(db, list(rows), user_id)


def public_page(db: Session, slug: str) -> dict[str, Any] | None:
    d = open_desk(db, Desk.slug == slug)
    if d is None:
        return None
    top = db.execute(
        select(DeskQuestion).where(DeskQuestion.desk_id == d.id, DeskQuestion.published.is_(True),
                                   DeskQuestion.status.in_(("answered", "resolved")))
        .order_by(DeskQuestion.ask_count.desc(), DeskQuestion.created_at.desc()).limit(20)
    ).scalars().all()
    # Counts only notes a reader may be shown: how many private notes exist is private too.
    notes = db.scalar(select(func.count()).select_from(DeskNote).where(DeskNote.desk_id == d.id, DeskNote.quotable.is_(True)))
    return {
        **public_head(d, name_of(db, d.owner_id)), "abstract": d.abstract, "note_count": notes,
        "top_questions": [published_view(q) for q in top],
        "join": {"message": "Ask this paper's desk anything, or open one for your own papers: join Agora.", "path": "/join"},
    }


def published_view(q: DeskQuestion) -> dict[str, Any]:
    return {"id": q.id, "question": q.text, "answered_by": q.answered_by, "asked": q.ask_count,
            "answer": q.answer if q.answered_by == "author" else clean_marks(q.answer, set()),  # the page lists no sources
            "label": LABELS.get(q.answered_by, AUTHOR_LABEL)}


# ------------------------------------------------------------------ settings, helpers, closing
def update_settings(db: Session, d: Desk, *, away: bool | None = None, away_message: str | None = None, digest: str | None = None,
                    ai_answers: bool | None = None, approve_first: int | None = None, allow_anonymous: bool | None = None) -> Desk:
    if digest is not None:
        if digest not in ("instant", "daily"):
            raise BadRequest("digest must be instant or daily")
        d.digest = digest
    if away_message is not None:
        check(away_message, "away message")
        d.away_message = away_message[:500]
    for k, v in (("away", away), ("ai_answers", ai_answers), ("approve_first", approve_first), ("allow_anonymous", allow_anonymous)):
        if v is not None:
            setattr(d, k, v)
    db.flush()
    if away is False:
        from .queue import flush_digest
        flush_digest(db, d)
    return d


def add_staff(db: Session, d: Desk, user_id: str) -> None:
    """Invite a helper. They see the paper only, and get no questions, until they accept."""
    from agora.modules.moderation import api as mod
    u = db.get(User, user_id)
    # One answer for "no such member", "blocked", "an AI" and "cannot be reached": none of them is told apart.
    if u is None or u.is_agent or user_id == d.owner_id or not mod.may_reach(db, d.owner_id, user_id):
        raise NotFound("this member cannot be invited")
    if _staff_row(db, d.id, user_id) is not None:
        return
    lock_desk(db, d.id)
    if db.scalar(select(func.count()).select_from(DeskStaff).where(DeskStaff.desk_id == d.id)) >= MAX_HELPERS:
        raise BadRequest(f"a desk can have at most {MAX_HELPERS} helpers")
    if not allow(db, d.owner_id, "frontdesk.invite", 20, DAY):
        raise too_many("too many invitations today; try again tomorrow")
    try:
        with db.begin_nested():
            db.add(DeskStaff(desk_id=d.id, user_id=user_id))
            db.flush()
    except IntegrityError:  # invited twice at once
        return
    notify(db, user_id, "frontdesk.helper", f"{name_of(db, d.owner_id)} asked you to help run a paper's desk", d.title[:200],
           {"desk_id": d.id})


def accept_staff(db: Session, desk_id: str, user_id: str) -> Desk:
    from agora.modules.moderation import api as mod
    row = _staff_row(db, desk_id, user_id)
    d = db.get(Desk, desk_id)
    if row is None or d is None or not mod.may_reach(db, d.owner_id, user_id):
        raise NotFound("desk not found")
    row.accepted_at = row.accepted_at or utcnow()
    db.flush()
    return d


def remove_staff(db: Session, desk_id: str, actor_id: str, user_id: str) -> Desk | None:
    """The owner removes a helper; a helper (or someone invited) may always leave. Returns the desk for the owner."""
    d = get_desk(db, desk_id)
    row = _staff_row(db, desk_id, user_id)
    if actor_id != d.owner_id and (actor_id != user_id or row is None):
        if is_staff(db, d, actor_id):
            raise Forbidden("only the desk owner can do this")
        raise NotFound("desk not found")
    if row is not None:
        db.delete(row)
        db.flush()
    return d if actor_id == d.owner_id else None


def close_desk(db: Session, d: Desk) -> None:
    """The owner closes the desk: its notes and questions go with it. A desk moderators took down stays on record."""
    if d.status == "taken_down":
        raise Conflict("this desk was taken down by a moderator; contact support to have it removed")
    purge(db, [d.id])


def purge(db: Session, desk_ids: list[str]) -> None:
    if desk_ids:
        list(db.scalars(select(Desk.id).where(Desk.id.in_(desk_ids)).order_by(Desk.id).with_for_update()))  # see lock_desk
        for model in (DeskNote, DeskQuestion, DeskStaff):
            db.execute(delete(model).where(model.desk_id.in_(desk_ids)))
        db.execute(delete(Desk).where(Desk.id.in_(desk_ids)))
    db.flush()


def too_many(why: str) -> HTTPException:
    return HTTPException(status_code=429, detail=why)
