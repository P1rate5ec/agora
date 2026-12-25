"""The public page of a posted paper: what a DOI of a review or an article leads to. No sign-in, nothing private: the
posted versions, authors' printed names, reviews of finished rounds (anonymous ones without a name) and journal
articles. A paper that is not posted answers 404 like an unknown one."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import NotFound

from . import doi, review
from .authors import listed_on
from .common import STATEMENT, authors_of
from .journals import NO_ISSN
from .models import PubDeposit, PubJournal, PubManuscript, PubSubmission, PubVersion


def _public_review(v: dict[str, Any]) -> dict[str, Any]:
    keep = ("id", "round", "recommendation", "summary", "strengths", "weaknesses", "comments", "signed", "doi",
            "doi_status", "date")
    return {**{k: v[k] for k in keep}, "reviewer": v["reviewer_name"] if v["signed"] else v.get("reviewer_alias", "Reviewer"),
            "is_test": doi.is_test(v["doi"]),
            "responses": [{"author_name": x["author_name"], "text": x["text"], "date": x["date"]} for x in v["responses"]]}


def paper(db: Session, manuscript_id: str) -> dict[str, Any]:
    ms = db.get(PubManuscript, manuscript_id)
    if ms is None or not ms.doi:
        raise NotFound("paper not found")
    vs = list(db.scalars(select(PubVersion).where(PubVersion.manuscript_id == ms.id, PubVersion.doi.is_not(None))
                         .order_by(PubVersion.number)))
    where = {d.version_id: d.target for d in db.scalars(select(PubDeposit).where(
        PubDeposit.manuscript_id == ms.id, PubDeposit.status == "published"))}
    newest = vs[-1] if vs else None
    # Agora shows the text itself only when it was deposited under the open licence chosen here; for another archive
    # the authors picked a licence there, so the page links to it.
    text = newest.content if newest and where.get(newest.id) == "zenodo" and ms.status != "withdrawn" else None
    everyone = authors_of(db, ms.id)
    listed = listed_on(db, everyone, newest)
    done = [r for r in review.reviews_of(db, ms.id) if review.round_is_over(ms, r)]
    arts = db.execute(select(PubSubmission, PubJournal).join(PubJournal, PubJournal.id == PubSubmission.journal_id)
                      .where(PubSubmission.manuscript_id == ms.id, PubSubmission.status == "published")).all()
    return {
        "id": ms.id, "title": ms.title, "abstract": ms.abstract, "keywords": ms.keywords, "license": ms.license,
        "format": ms.fmt, "doi": ms.doi, "is_test": doi.is_test(ms.doi), "withdrawn": ms.status == "withdrawn",
        "withdrawn_reason": ms.withdrawn_reason, 
        "authors": [{"name": a.name, "roles": a.roles, "earlier_only": a not in listed} for a in everyone],
        "references": ms.references, "funding": ms.funding, "content": text,
        "versions": [{"number": v.number, "doi": v.doi, "is_test": doi.is_test(v.doi), "date": v.created_at.date().isoformat()}
                     for v in vs],
        "reviews": [_public_review(v) for v in review.views(db, done, "")],
        "articles": [{"id": s.id, "journal": j.name, "issn": None if j.issn == NO_ISSN else j.issn, "doi": s.doi,
                      "doi_status": s.doi_status, "is_test": doi.is_test(s.doi),
                      "date": s.published_at.date().isoformat() if s.published_at else None} for s, j in arts],
        "statement": STATEMENT,
    }
