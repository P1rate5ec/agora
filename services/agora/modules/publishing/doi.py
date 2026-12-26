"""DOIs for reviews and journal articles, and where their public pages are.

A DOI is only ever asked for when it can lead somewhere: the web app has a public https address, the publishing module
is open to everyone (its public page answers) and a DOI service is connected. Otherwise the record says "none" and the
screens say so. In dev and tests an in-memory stand-in gives DOIs with a test prefix, marked as `test`.

doi_status: none | test | pending (asked for, not sent yet) | submitted (at the agency, may take days) | failed."""
from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core import events, release, sideeffects
from agora.core.auth import url_is_local
from agora.core.ids import utcnow
from agora.core.meetings import web_url
from agora.core.models import User

from . import clients
from .authors import listed_on
from .common import authors_of, lock, user_name
from .models import PubJournal, PubManuscript, PubReview, PubSubmission, PubVersion

log = logging.getLogger("agora.publishing")
KIND = "publishing.register_doi"
TEST_PREFIXES = ("10.5072/", "10.5555/")  # Zenodo's sandbox and Crossref's documentation prefix: never resolve


def is_test(doi: str | None) -> bool:
    return bool(doi) and str(doi).lower().startswith(TEST_PREFIXES)


def paper_url(manuscript_id: str) -> str:
    return f"{web_url()}/paper/{manuscript_id}"


def pages_are_public() -> bool:
    u = web_url()
    return urlsplit(u).scheme == "https" and not url_is_local(u) and release.channel("publishing") in ("core", "ga")


def _is_fake(client: Any) -> bool:
    return bool(getattr(client, "offline", False))


def available() -> bool:
    c = clients.get_doi()
    return c is not None and (_is_fake(c) or pages_are_public())


def _metadata(db: Session, kind: str, row: PubReview | PubSubmission) -> dict[str, Any]:
    ms = db.get(PubManuscript, row.manuscript_id)
    assert ms is not None
    base = {"date": utcnow().date().isoformat(), "suffix": f"agora.{kind}.{row.id}"}
    if isinstance(row, PubReview):
        who = db.get(User, row.reviewer_id) if row.signed and row.reviewer_id else None
        return {**base, "title": f"Review of: {ms.title}"[:300], "url": f"{paper_url(ms.id)}#review-{row.id}",
                "reviewed_doi": ms.doi or "", "signed": row.signed, "recommendation": row.recommendation,
                "authors": [{"name": user_name(db, who.id), "orcid": who.orcid}] if who else []}
    j = db.get(PubJournal, row.journal_id)
    assert j is not None
    return {**base, "title": ms.title, "url": f"{paper_url(ms.id)}#article-{row.id}", "abstract": ms.abstract,
            "journal": {"name": j.name, "issn": j.issn}, 
            "authors": [{"name": a.name} for a in listed_on(db, authors_of(db, ms.id), db.get(PubVersion, row.version_id))]}


def request(db: Session, kind: str, row: PubReview | PubSubmission) -> None:
    """Ask for a DOI if one can be given. The stand-in answers at once; a real agency is called after commit."""
    c = clients.get_doi()
    if row.doi or c is None:
        return
    if _is_fake(c):
        res = c.register(kind, _metadata(db, kind, row))
        row.doi, row.doi_status = res["doi"], "test"
    elif pages_are_public():
        row.doi_status = "pending"
        # A review's page shows it once its round is closed: `release_reviews` sends it then.
        if kind != "review":
            sideeffects.enqueue(db, KIND, {"kind": kind, "id": row.id}, key=f"{KIND}:{row.id}")
    db.flush()


def release_reviews(db: Session, manuscript_id: str) -> None:
    for r in db.scalars(select(PubReview).where(PubReview.manuscript_id == manuscript_id,
                                                PubReview.doi_status == "pending")):
        sideeffects.enqueue(db, KIND, {"kind": "review", "id": r.id}, key=f"{KIND}:{r.id}")


@sideeffects.handler(KIND, isolated=True)
def _register(db: Session, payload: dict[str, Any]) -> None:
    model: Any = PubReview if payload["kind"] == "review" else PubSubmission
    row = lock(db, model, payload["id"], "record")
    if row.doi or row.doi_status != "pending":
        return
    c = clients.get_doi()
    if c is None or not pages_are_public():
        raise sideeffects.Held("no DOI service here")
    try:
        res = c.register(payload["kind"], _metadata(db, payload["kind"], row))
    except clients.ClientError as e:
        if e.transient:
            raise
        row.doi_status = "failed"
        log.error("DOI registration refused (%s)", e.status)
        return
    row.doi, row.doi_status = res["doi"], "submitted"
    if isinstance(row, PubSubmission):
        row.crossref = {k: v for k, v in res.items() if k != "doi"}
    db.flush()
    events.publish(db, "publishing.doi_registered", {"record_id": row.id, "kind": payload["kind"]})
