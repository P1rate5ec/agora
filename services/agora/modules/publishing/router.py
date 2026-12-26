"""Publishing routes: manuscripts, versions, authors, deposits, checks and badges. Group members and listed authors
only. Reviews: router_review.py. Journals: router_journals.py."""
from __future__ import annotations

from typing import Any

from fastapi import Depends, File, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field

from agora.core import groups
from agora.fieldlimits import BLOB, CODE, HASH, ID, ITEMS, LINE, NAME, ROWS, TEXT, URL, Code, Text
from agora.modules.tripwire.api import exports_open

from . import authors, badges, deposits, integrity, manuscripts, views
from .base import DB, Human, Me, router
from .common import get_manuscript, limit, require_group_member, require_reader
from .models import PubManuscript


class ManuscriptIn(BaseModel):
    group_id: str = Field(max_length=ID)
    title: str = Field(max_length=NAME)
    abstract: str = Field("", max_length=TEXT)
    format: str = Field("markdown", max_length=CODE)
    keywords: list[Text] = Field([], max_length=ITEMS)
    license: str = Field("CC-BY-4.0", max_length=CODE)
    funding: list[Text] = Field([], max_length=ITEMS)
    references: list[Text] = Field([], max_length=ROWS)
    content: str = Field("", max_length=BLOB)
    ledger_subject_id: str | None = Field(None, max_length=ID)


class MetaIn(BaseModel):
    title: str | None = Field(None, max_length=NAME)
    abstract: str | None = Field(None, max_length=TEXT)
    format: str | None = Field(None, max_length=CODE)
    keywords: list[Text] | None = Field(None, max_length=ITEMS)
    license: str | None = Field(None, max_length=CODE)
    funding: list[Text] | None = Field(None, max_length=ITEMS)
    references: list[Text] | None = Field(None, max_length=ROWS)


class VersionIn(BaseModel):
    content: str = Field(max_length=BLOB)
    note: str = Field("", max_length=LINE)


class AuthorIn(BaseModel):
    user_id: str = Field(max_length=ID)
    roles: list[Code] = Field([], max_length=20)


class AuthorsIn(BaseModel):
    """`manual`: the author list in order. Without it the list comes from the group's contribution ledger."""

    manual: list[AuthorIn] | None = Field(None, max_length=authors.MAX_AUTHORS)
    ledger_subject_id: str | None = Field(None, max_length=ID)


class ConfirmIn(BaseModel):
    """`approval`: the code from the manuscript page the author looked at (text, details and author list)."""

    orcid_consent: bool = False
    version_id: str | None = Field(None, max_length=ID)
    approval: str = Field(min_length=1, max_length=HASH)


class PreprintIn(BaseModel):
    target: str = Field("zenodo", max_length=CODE)
    version_id: str | None = Field(None, max_length=ID)
    post_to_feed: bool = True


class ExternalIn(BaseModel):
    identifier: str = Field(max_length=URL)
    post_to_feed: bool = False


class ReasonIn(BaseModel):
    reason: str = Field(max_length=LINE)


class OpenIn(BaseModel):
    kind: str = Field(max_length=CODE)
    url: str = Field(max_length=URL)
    sha256: str = Field("", max_length=HASH)
    ip_record_id: str | None = Field(None, max_length=ID)


def _ms(db: DB, ms_id: str, user_id: str) -> PubManuscript:
    ms = get_manuscript(db, ms_id)
    require_reader(db, ms, user_id)
    return ms


def _view(db: DB, ms: PubManuscript, p: Me, with_content: bool = False) -> dict[str, Any]:
    return views.manuscript_view(db, ms, with_content, p.user_id, human=not p.is_agent)


@router.post("/manuscripts", status_code=201)
def create(body: ManuscriptIn, p: Human, db: DB):
    ms = manuscripts.create(db, p.user_id, body.group_id, body.title, body.abstract, body.format, body.keywords,
                            body.license, body.funding, body.references, body.content, body.ledger_subject_id)
    return _view(db, ms, p)


@router.get("/manuscripts")
def list_mine(p: Me, db: DB, group_id: str | None = None):
    """One group's manuscripts, or without `group_id` all the caller can work on. Newest change first."""
    return views.list_for(db, p.user_id, group_id)


@router.get("/manuscripts/{ms_id}")
def get_one(ms_id: str, p: Me, db: DB, content: bool = False):
    return _view(db, _ms(db, ms_id, p.user_id), p, with_content=content)


@router.patch("/manuscripts/{ms_id}")
def patch(ms_id: str, body: MetaIn, p: Human, db: DB):
    f = body.model_dump()
    ms = manuscripts.update_meta(db, get_manuscript(db, ms_id), p.user_id, fmt=f.pop("format"), **f)
    return _view(db, ms, p)


@router.delete("/manuscripts/{ms_id}", status_code=204)
def delete_draft(ms_id: str, p: Human, db: DB) -> None:
    """Delete an unposted draft with all its versions."""
    manuscripts.delete_draft(db, get_manuscript(db, ms_id), p.user_id)


@router.post("/manuscripts/{ms_id}/withdraw")
def withdraw(ms_id: str, body: ReasonIn, p: Human, db: DB):
    """Mark a posted paper as withdrawn, with a public reason. It cannot be unpublished."""
    return _view(db, manuscripts.withdraw(db, _ms(db, ms_id, p.user_id), p.user_id, body.reason), p)


@router.post("/manuscripts/{ms_id}/versions", status_code=201)
def add_version(ms_id: str, body: VersionIn, p: Human, db: DB):
    v = manuscripts.add_version(db, ms_id, p.user_id, body.content, body.note)
    return {"id": v.id, "number": v.number, "sha256": v.sha256}


@router.get("/manuscripts/{ms_id}/versions/{number}")
def get_version(ms_id: str, number: int, p: Me, db: DB):
    return views.version_view(db, _ms(db, ms_id, p.user_id), number)


@router.get("/manuscripts/{ms_id}/versions/{number}/download", dependencies=[Depends(exports_open)])
def download(ms_id: str, number: int, p: Human, db: DB) -> Response:
    """The source text as a file (.md or .tex)."""
    ms = _ms(db, ms_id, p.user_id)
    v = views.get_version(db, ms, number)
    kind = "text/markdown" if ms.fmt == "markdown" else "application/x-tex"
    return Response(v.content.encode("utf-8"), media_type=f"{kind}; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="{views.download_name(ms, number)}"', "X-Content-Type-Options": "nosniff"})


@router.get("/manuscripts/{ms_id}/diff")
def diff(ms_id: str, old: int, new: int, p: Human, db: DB):
    ms = _ms(db, ms_id, p.user_id)
    limit(db, p.user_id, "diff", 200)
    return views.diff(db, ms, old, new)


@router.post("/manuscripts/{ms_id}/authors/sync")
def sync_authors(ms_id: str, body: AuthorsIn, p: Human, db: DB):
    ms = get_manuscript(db, ms_id)
    authors.sync_authors(db, ms, p.user_id, [a.model_dump() for a in body.manual] if body.manual else None,
                         body.ledger_subject_id)
    return _view(db, ms, p)["authors"]


@router.post("/manuscripts/{ms_id}/authors/confirm")
def confirm(ms_id: str, body: ConfirmIn, p: Human, db: DB):
    a = authors.confirm_authorship(db, _ms(db, ms_id, p.user_id), p.user_id, body.approval, body.orcid_consent,
                                   body.version_id)
    return {"user_id": a.user_id, "confirmed_at": a.confirmed_at.isoformat() if a.confirmed_at else None}


@router.post("/manuscripts/{ms_id}/authors/step-down", status_code=204)
def step_down(ms_id: str, p: Human, db: DB) -> None:
    """The caller takes themselves off the author list (before posting)."""
    authors.step_down(db, _ms(db, ms_id, p.user_id), p.user_id)


@router.post("/manuscripts/{ms_id}/ready")
def ready(ms_id: str, p: Human, db: DB):
    return _view(db, manuscripts.mark_ready(db, get_manuscript(db, ms_id), p.user_id), p)


@router.post("/manuscripts/{ms_id}/reopen")
def reopen(ms_id: str, p: Human, db: DB):
    """Back from ready to draft; confirmations are cleared."""
    return _view(db, manuscripts.reopen(db, get_manuscript(db, ms_id), p.user_id), p)


@router.post("/manuscripts/{ms_id}/preprint", status_code=201)
def preprint(ms_id: str, body: PreprintIn, p: Human, db: DB):
    """Post the newest version (also: try a failed deposit again). Status `sending` until the archive has answered."""
    return deposits.post_preprint(db, _ms(db, ms_id, p.user_id), p.user_id, body.target, body.version_id, body.post_to_feed)


@router.post("/manuscripts/{ms_id}/deposits/{dep_id}/confirm")
def confirm_external(ms_id: str, dep_id: str, body: ExternalIn, p: Human, db: DB):
    return deposits.confirm_external_submission(db, _ms(db, ms_id, p.user_id), dep_id, p.user_id, body.identifier,
                                                body.post_to_feed)


@router.delete("/manuscripts/{ms_id}/deposits/{dep_id}", status_code=204)
def cancel_deposit(ms_id: str, dep_id: str, p: Human, db: DB) -> None:
    """Drop a prepared package or a failed deposit."""
    deposits.cancel(db, _ms(db, ms_id, p.user_id), dep_id, p.user_id)


@router.get("/manuscripts/{ms_id}/badges")
def get_badges(ms_id: str, p: Me, db: DB):
    return badges.refresh(db, _ms(db, ms_id, p.user_id))


@router.post("/manuscripts/{ms_id}/badges/open", status_code=201)
def claim_badge(ms_id: str, body: OpenIn, p: Human, db: DB):
    b = badges.claim_open(db, get_manuscript(db, ms_id), p.user_id, body.kind, body.url, body.sha256, body.ip_record_id)
    return {"kind": b.kind, "evidence": b.evidence, "seal_id": b.seal_id}


@router.get("/manuscripts/{ms_id}/figures")
def list_figures(ms_id: str, p: Me, db: DB):
    return integrity.list_figures(db, _ms(db, ms_id, p.user_id))


@router.post("/manuscripts/{ms_id}/figures", status_code=201)
def upload_figure(ms_id: str, p: Human, db: DB, file: UploadFile = File(...)):
    """Register a figure image for duplicate detection (hashes only are stored)."""
    ms = get_manuscript(db, ms_id)
    require_group_member(db, ms, p.user_id)
    f = integrity.add_figure(db, ms, p.user_id, file.filename or "figure", file.file.read(integrity.MAX_FIGURE_BYTES + 1))
    return {"id": f.id, "filename": f.filename, "phash": f.phash, "width": f.width, "height": f.height}


@router.delete("/manuscripts/{ms_id}/figures/{figure_id}", status_code=204)
def remove_figure(ms_id: str, figure_id: str, p: Human, db: DB) -> None:
    ms = get_manuscript(db, ms_id)
    require_group_member(db, ms, p.user_id)
    integrity.remove_figure(db, ms, figure_id)


@router.get("/manuscripts/{ms_id}/integrity")
def integrity_report(ms_id: str, p: Me, db: DB):
    """Local screening report for the latest version: text overlap, duplicate figures, reference checks."""
    ms = _ms(db, ms_id, p.user_id)
    v = manuscripts.latest_version(db, ms.id)
    if v is None:
        raise HTTPException(status_code=409, detail="no version to screen")
    limit(db, p.user_id, "integrity", 60)
    return integrity.screen(db, ms, v, own_group=groups.is_member(db, ms.group_id, p.user_id))


# The other two files add their routes to the same router.
from . import router_journals, router_review  # noqa: F401
