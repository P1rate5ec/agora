"""What leaves the module. Nothing here reads the sealed text except `detail`, through `service.read_full_text`."""
from __future__ import annotations

import os
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agora.core import crypto

from . import matches, service, terms
from .models import Idea, IdeaMatch, IdeaReveal, IdeaScore


def flag_on() -> bool:
    return os.environ.get("AGORA_FLAG_IDEAMARKET", "0") == "1"


def _iso(v: Any) -> str | None:
    return v.isoformat() if v else None


def _prior_art(db: Session, idea: Idea, viewer_id: str | None) -> dict | None:
    """The stored hint without ideas that are gone since, or whose owner and the viewer have blocked each other."""
    if not idea.prior_art:
        return None
    kept = []
    for s in idea.prior_art.get("similar") or []:
        source = str(s.get("source", ""))
        if source.startswith("agora:idea:"):
            o = db.get(Idea, source.removeprefix("agora:idea:"))
            if o is None or o.status in service.HIDDEN or (viewer_id and service._blocked(db, o.owner_id, viewer_id)):
                continue
        kept.append(s)
    return {**idea.prior_art, "similar": kept}


def card(db: Session, idea: Idea, viewer_id: str | None = None, marks: dict | None = None) -> dict:
    """Teaser card: safe for anyone signed in. Never contains the full text, nor a hash a guess could be tested on."""
    sealed = idea.sha256 if viewer_id == idea.owner_id else service.public_fingerprint(idea) or None
    return {"id": idea.id, "title": idea.title, "teaser": idea.teaser, "fields": idea.fields or [],
            "scores": marks if marks is not None else service.aggregate(db, idea.id),
            "prior_art": _prior_art(db, idea, viewer_id), "status": idea.status, "terms": idea.terms,
            "owner_id": idea.owner_id, "seal_id": idea.seal_id, "sha256": sealed, "version": idea.version or 1,
            "created_at": _iso(idea.created_at)}


def cards(db: Session, ideas: list[Idea], viewer_id: str) -> list[dict]:
    marks = service.aggregates(db, ideas) if ideas else {}
    return [card(db, i, viewer_id, marks[i.id]) for i in ideas]


def score_out(s: IdeaScore, idea: Idea) -> dict:
    return {"novelty": s.novelty, "specificity": s.specificity, "feasibility": s.feasibility, "note": s.note,
            "current": (s.version or 1) == (idea.version or 1), "updated_at": _iso(s.updated_at)}


def detail(db: Session, idea: Idea, viewer_id: str, is_agent: bool = False) -> dict:
    # agents never receive a revealed idea
    full = None if is_agent and idea.owner_id != viewer_id else service.read_full_text(db, idea, viewer_id)
    out = {**card(db, idea, viewer_id), "full_text": full, "full_text_visible": full is not None,
           "secret_code": crypto.open_secret(idea.salt_enc) if full is not None else None,
           "public_warning": terms.PUBLIC_WARNING, "notice": terms.NOTICE, "matching_enabled": flag_on(), "mine": idea.owner_id == viewer_id}
    if idea.owner_id != viewer_id:
        mine = service.my_score(db, idea.id, viewer_id)
        why = service.score_block(db, idea, viewer_id)
        out.update(my_score=score_out(mine, idea) if mine else None, can_score=why is None, score_block=why)
    return out


def match_out(db: Session, m: IdeaMatch, viewer_id: str) -> dict:
    idea = db.get(Idea, m.idea_id)
    agreement = m.agreement
    if agreement is None and idea is not None:  # a match from before the text was kept
        agreement = terms.agreement_text(idea.title, service.public_fingerprint(idea), idea.seal_id, m.terms)
    owner = viewer_id == m.owner_id
    shown = owner or not service._blocked(db, m.owner_id, viewer_id)  # the agreement stays; later edits are not theirs
    out = {"id": m.id, "status": m.status, "idea_id": m.idea_id,
           "idea": card(db, idea, viewer_id) if idea and shown else None, "owner_id": m.owner_id, "builder_id": m.builder_id,
           "role": "owner" if owner else "builder", "pitch": m.pitch, "terms": m.terms,
           "terms_by_me": m.terms_by == viewer_id, "agreement": agreement or "", "agreement_sha256": m.agreement_sha256,
           "overlap_check": m.overlap_check, "overlap": (m.overlap or {}).get("answers"),
           "owner_signed": m.owner_signed_at is not None, "builder_signed": m.builder_signed_at is not None,
           "can_read_full_text": m.status == "signed", "deal_id": m.deal_id, "deal_state": matches.deal_state(db, m),
           "payments_available": service._escrow() is not None, "overlap_available": service._referee() is not None,
           "expires_at": _iso(m.expires_at), "created_at": _iso(m.created_at), "notice": terms.NOTICE}
    if owner and m.status == "signed":
        n, first = db.execute(select(func.count(), func.min(IdeaReveal.created_at))
                              .where(IdeaReveal.match_id == m.id)).one()
        out["reads"] = {"count": int(n), "first_at": _iso(first)}
    return out
