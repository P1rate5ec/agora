"""Functions other modules may call. None of them returns the full idea text except `full_text_for`, which
applies the same rule as the HTTP route (owner, or builder with a fully signed Idea Agreement)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from agora.core import crypto

from . import matches, service
from .models import Idea, IdeaMatch, IdeaReveal, IdeaScore
from .views import card as _card  # "_" = not gated: export, deletion
from .views import flag_on


def is_enabled() -> bool:
    """True when the matching/payment half is on (AGORA_FLAG_IDEAMARKET=1)."""
    return flag_on()


def teaser_card(db: Session, idea_id: str) -> dict | None:
    idea = db.get(Idea, idea_id)
    return _card(db, idea) if idea is not None and idea.status not in service.HIDDEN else None


def scores(db: Session, idea_id: str) -> dict:
    return service.aggregate(db, idea_id)


def has_signed_agreement(db: Session, idea_id: str, builder_id: str) -> bool:
    return service.signed_match(db, idea_id, builder_id) is not None


def full_text_for(db: Session, idea_id: str, viewer_id: str) -> str | None:
    idea = db.get(Idea, idea_id)
    return service.read_full_text(db, idea, viewer_id) if idea is not None else None


def expire_matches(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Job: end unsigned matches nobody moved for 30 days."""
    return matches.expire(db, now)


def export_user_data(db: Session, user_id: str) -> dict:
    ideas = db.scalars(select(Idea).where(Idea.owner_id == user_id)).all()
    rows = db.scalars(select(IdeaMatch).where(or_(IdeaMatch.owner_id == user_id, IdeaMatch.builder_id == user_id))).all()
    given = db.scalars(select(IdeaScore).where(IdeaScore.expert_id == user_id)).all()

    def at(v: datetime | None) -> str | None:
        return v.isoformat() if v else None

    return {"ideas": [{**_card(db, i, user_id), "full_text": service.read_full_text(db, i, user_id),
                       "secret_code": crypto.open_secret(i.salt_enc)} for i in ideas],
            "matches": [{"id": m.id, "idea_id": m.idea_id, "status": m.status,
                         "role": "owner" if m.owner_id == user_id else "builder",
                         "pitch": m.pitch if m.builder_id == user_id else None, "terms": m.terms,
                         "agreement": m.agreement, "agreement_sha256": m.agreement_sha256,
                         "owner_signed_at": at(m.owner_signed_at), "builder_signed_at": at(m.builder_signed_at),
                         "deal_id": m.deal_id} for m in rows],
            "scores_given": [{"idea_id": s.idea_id, "novelty": s.novelty, "specificity": s.specificity,
                              "feasibility": s.feasibility, "note": s.note} for s in given]}


def delete_user_data(db: Session, user_id: str) -> None:
    """user.deleted: withdraw and blank the user's ideas (also where another idea's prior-art hint names them), drop
    their scores, end open matches. Signed matches keep the agreement (the other party's contract record), without
    the pitch."""
    gone = set()
    for idea in db.scalars(select(Idea).where(Idea.owner_id == user_id)):
        idea.status, idea.teaser, idea.full_text_enc, idea.title = "withdrawn", "[deleted]", "", "[deleted]"
        idea.salt_enc = None if idea.salt_enc is None else ""  # "" keeps it apart from a plain hash
        idea.fields, idea.prior_art, idea.terms = [], None, {**(idea.terms or {}), "note": ""}
        gone.add(f"agora:idea:{idea.id}")
    if gone:
        for idea in db.scalars(select(Idea).where(Idea.prior_art.is_not(None))):
            similar = (idea.prior_art or {}).get("similar") or []
            if any(s.get("source") in gone for s in similar):
                idea.prior_art = {**(idea.prior_art or {}), "similar": [s for s in similar if s.get("source") not in gone]}
    for s in db.scalars(select(IdeaScore).where(IdeaScore.expert_id == user_id)):
        db.delete(s)
    for m in db.scalars(select(IdeaMatch).where(or_(IdeaMatch.owner_id == user_id, IdeaMatch.builder_id == user_id))):
        if m.builder_id == user_id:
            m.pitch = ""
        if m.status == "signed":
            continue
        if m.status in matches.OPEN:
            m.status, m.expires_at, m.owner_signed_at, m.builder_signed_at = "expired", None, None, None
            matches.tell(db, m, matches.other(m, user_id), "closed", "A match on an idea has ended")
        m.agreement, m.terms = "", {**(m.terms or {}), "note": ""}
    for r in db.scalars(select(IdeaReveal).where(IdeaReveal.viewer_id == user_id)):
        r.viewer_id = "deleted"
    db.flush()


PERIODIC_JOBS = [("ideamarket.expire_matches", expire_matches, 3600)]
