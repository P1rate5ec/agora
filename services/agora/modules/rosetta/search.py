"""Literature search client for Rosetta: works in OTHER fields. A fake is used in tests (no network).

The real client follows the public OpenAlex docs (`/works?search=...`) and is NOT verified against the live API.
Field exclusion is also applied client-side in `service`, so a wrong server filter cannot leak own-field papers.
"""
from __future__ import annotations

import os
import re
from typing import Any, Protocol

import httpx

_EMAIL = re.compile(r"^[^@\s<>\"']+@[^@\s<>\"']+\.[A-Za-z]{2,}$")
_PLACEHOLDER_DOMAINS = (".invalid", ".example", ".test", ".localhost", "@example.com", "@example.org", "@example.net")


def _contact() -> str:
    """The operator's contact address (the same setting the integrations module uses). Placeholders are never sent."""
    v = os.environ.get("AGORA_INTEGRATIONS_CONTACT_EMAIL", "").strip()
    return v if _EMAIL.match(v) and not v.lower().endswith(_PLACEHOLDER_DOMAINS) else ""


def user_agent() -> str:
    c = _contact()
    return "Agora/0.1 (research collaboration app" + (f"; mailto:{c})" if c else ")")


def _auth_params() -> dict[str, str]:
    out = {}
    key = os.environ.get("AGORA_INTEGRATIONS_OPENALEX_API_KEY", "").strip()
    if key:
        out["api_key"] = key
    if _contact():
        out["mailto"] = _contact()
    return out


class WorksSearch(Protocol):
    def search(self, query: str, exclude_fields: list[str], limit: int = 10) -> list[dict[str, Any]]:
        """Works as {id, doi, title, abstract, year, field, authors: [{name, orcid, openalex_id, corresponding}]}."""
        ...


def _abstract(inv: dict[str, list[int]] | None) -> str:
    slots: dict[int, str] = {}
    for word, positions in (inv or {}).items():
        for p in positions:
            slots[p] = word
    return " ".join(slots[i] for i in sorted(slots))


class OpenAlexSearch:
    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self._http = httpx.Client(base_url="https://api.openalex.org", transport=transport, timeout=8.0,
                                  headers={"User-Agent": user_agent()})

    def search(self, query: str, exclude_fields: list[str], limit: int = 10) -> list[dict[str, Any]]:
        r = self._http.get("/works", params={**_auth_params(), "search": query[:300],
                                             "per-page": min(limit * 2, 50)})
        r.raise_for_status()
        out = []
        for w in r.json().get("results", []):
            topic = w.get("primary_topic") or {}
            authors = []
            for a in w.get("authorships") or []:
                au = a.get("author") or {}
                authors.append({"name": au.get("display_name") or "", "orcid": au.get("orcid"),
                                "openalex_id": au.get("id"), "corresponding": bool(a.get("is_corresponding"))})
            out.append({"id": (w.get("id") or "").rsplit("/", 1)[-1], "doi": w.get("doi"), "title": w.get("title") or "",
                        "abstract": _abstract(w.get("abstract_inverted_index")), "year": w.get("publication_year"),
                        "field": (topic.get("field") or {}).get("display_name") or "", "authors": authors})
        return out


class FakeSearch:
    """Returns canned works for any query (or per-query via `by_query`); records the calls."""

    offline = False  # True only for the stand-in used when no real search is configured

    def __init__(self, works: list[dict[str, Any]] | None = None, by_query: dict[str, list[dict[str, Any]]] | None = None):
        self.works = works or []
        self.by_query = by_query or {}
        self.calls: list[tuple[str, list[str]]] = []

    def search(self, query: str, exclude_fields: list[str], limit: int = 10) -> list[dict[str, Any]]:
        self.calls.append((query, list(exclude_fields)))
        return list(self.by_query.get(query, self.works))[:limit]


_client: WorksSearch | None = None


def client_from_settings() -> WorksSearch:
    """AGORA_ROSETTA_SEARCH: auto (default; OpenAlex only when AGORA_INTEGRATIONS_LIVE=1) | openalex | fake.
    Dev and tests never reach the network unless one of those is set."""
    from agora.core.config import get_settings

    s = get_settings()
    name = s.rosetta_search.strip().lower()
    if name == "openalex" or (name == "auto" and s.integrations_live.strip() == "1"):
        return OpenAlexSearch()
    if name in ("auto", "fake"):
        fake = FakeSearch()
        fake.offline = name == "auto"
        return fake
    raise LookupError(f"unknown AGORA_ROSETTA_SEARCH {name!r} (auto | openalex | fake)")


def get_client() -> WorksSearch:
    global _client
    if _client is None:
        _client = client_from_settings()
    return _client


def available() -> bool:
    """False when no literature search is configured: the member is told, never shown an empty report as a result."""
    return not getattr(get_client(), "offline", False)


def set_client(client: WorksSearch | None) -> None:
    global _client
    _client = client
