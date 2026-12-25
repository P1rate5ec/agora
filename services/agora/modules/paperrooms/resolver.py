"""Paper metadata: `integrations.api.resolve_paper` (fixed metadata services, never the member's link), the details a
member typed in, or nothing but the identifier. A link is only ever read as text to find a DOI or arXiv id in it
(identifiers.py), so no request can be steered to an address a member chose."""
from __future__ import annotations

import hashlib
from typing import Any, Protocol
from urllib.parse import quote

from sqlalchemy.orm import Session

from agora.core.errors import BadRequest

from .identifiers import PaperId
from .text import one_line, safe_url


class PaperResolver(Protocol):
    def resolve(self, identifier: str) -> dict[str, Any] | None: ...


class FakePaperResolver:
    """Offline resolver for tests and dev: returns canned metadata by key, else None."""

    def __init__(self, papers: dict[str, dict[str, Any]] | None = None) -> None:
        self.papers = papers or {}
        self.calls: list[str] = []

    def resolve(self, identifier: str) -> dict[str, Any] | None:
        self.calls.append(identifier)
        return self.papers.get(identifier)


_resolver: PaperResolver | None = None


def set_resolver(r: PaperResolver | None) -> None:
    global _resolver
    _resolver = r


def _identifier_string(pid: PaperId) -> str:
    return f"arXiv:{pid.arxiv_id}" if pid.arxiv_id else (pid.doi or "")


def _citations(doi: str | None) -> tuple[str | None, list[str]]:
    """(OpenAlex id, ids of the works it cites) for the literature map. Nothing without the live client."""
    if not doi:
        return None, []
    try:
        from agora.modules.integrations.api import openalex_client

        client = openalex_client()
        if not getattr(client, "base_url", ""):  # the offline stand-in
            return None, []
        data = client._get(f"/works/https://doi.org/{quote(doi, safe='/')}", select="id,referenced_works").json()
        own = str(data.get("id") or "").rsplit("/", 1)[-1][:32] or None
        return own, [str(x).rsplit("/", 1)[-1] for x in data.get("referenced_works") or []][:500]
    except Exception:  # noqa: BLE001 - the map only loses its lines
        return None, []


def _year(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and 1000 <= value <= 2200 else None


def paper_url(doi: str | None, arxiv_id: str | None) -> str:
    if arxiv_id:
        return f"https://arxiv.org/abs/{quote(arxiv_id, safe='/')}"
    return f"https://doi.org/{quote(doi, safe='/')}" if doi else ""


def resolve_metadata(db: Session, pid: PaperId) -> dict[str, Any]:
    """Always returns a dict with at least doi/arxiv_id/url/title (title falls back to the identifier); `resolved`
    says whether the paper was found."""
    ident = _identifier_string(pid)
    meta: dict[str, Any] | None = None
    openalex_id: str | None = None
    try:
        if _resolver is not None:
            meta = _resolver.resolve(ident)
        else:
            from agora.modules.integrations.api import resolve_paper

            meta = resolve_paper(ident)
    except Exception:  # noqa: BLE001 - module missing or upstream failure: degrade
        meta = None
    meta = dict(meta or {})
    doi = (meta.get("doi") or pid.doi or "") or None
    arxiv_id = meta.get("arxiv_id") or pid.arxiv_id
    refs = meta.get("references")
    if meta and refs is None and _resolver is None:
        openalex_id, refs = _citations(doi)
    return {
        "title": one_line(str(meta.get("title") or ident), 500),
        "abstract": str(meta.get("abstract") or "")[:6000],
        "authors": [one_line(str(a), 200) for a in (meta.get("authors") or [])][:100],
        "year": _year(meta.get("year")),
        "doi": doi.lower()[:300] if doi else None,
        "arxiv_id": arxiv_id.lower()[:64] if arxiv_id else None,
        "url": safe_url(meta.get("url")) or paper_url(doi, arxiv_id),
        "references": [str(r).lower() for r in (refs or [])][:500],
        "links": [str(x) for x in (meta.get("links") or [])][:50],
        "openalex_id": meta.get("openalex_id") or openalex_id,
        "resolved": bool(meta.get("title")),
    }


def manual_key(title: str, year: int | None) -> str:
    """The key of a paper without a DOI or arXiv id."""
    return "manual:" + hashlib.sha256(f"{' '.join(title.lower().split())}|{year or ''}".encode()).hexdigest()[:40]


def typed_metadata(db: Session, details: dict[str, Any], pid: PaperId | None) -> dict[str, Any]:
    """Details a member typed in because the paper was not found (or has no identifier). Checked like any text shown
    to other members; the link must be an ordinary public web address."""
    from agora.modules.moderation import api as mod

    title = one_line(details.get("title") or "", 500)
    if len(title) < 3:
        raise BadRequest("Give the paper's title.")
    url = (details.get("url") or "").strip()
    if url and not safe_url(url):
        raise BadRequest("That link does not look like a public web address. Leave it out or check it.")
    abstract = (details.get("abstract") or "").strip()[:6000]
    authors = [a for a in (one_line(x, 200) for x in details.get("authors") or []) if a][:100]
    if not mod.check_text(" ".join([title, abstract, *authors]))[0]:
        raise BadRequest("These details were not accepted by the content filter. Please reword them.")
    doi, arxiv_id = (pid.doi, pid.arxiv_id) if pid else (None, None)
    return {"title": title, "abstract": abstract, "authors": authors, "year": _year(details.get("year")), "doi": doi,
            "arxiv_id": arxiv_id, "url": safe_url(url) or paper_url(doi, arxiv_id), "references": [], "links": [],
            "openalex_id": None, "resolved": False}
