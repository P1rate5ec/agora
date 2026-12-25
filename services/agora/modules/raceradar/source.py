"""Where new preprints come from. `ArxivSource` talks to arXiv (only with AGORA_INTEGRATIONS_LIVE=1, the switch the
integrations module uses); otherwise `LocalSource`, a declared fake, hands over whatever the integrations module's
offline client has (nothing by default). Tests swap in `FakeSource` with `set_source`."""
from __future__ import annotations

import os
import re
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import datetime
from typing import Any, ClassVar, Protocol

import httpx

ATOM = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom"}
PAGE = 200
MAX_PAGES = 15
PAUSE_SECONDS = 3.0  # arXiv asks automated clients to leave this between requests


class SourceDown(RuntimeError):
    """The preprint service could not be read; the watch keeps its place and tries again."""


class PreprintSource(Protocol):
    cut_short: set[str]  # categories whose last fetch stopped at the page limit
    fake: bool  # True = no real preprints: the screen says so and production must not promise a watch

    def fetch(self, category: str, since: datetime) -> list[dict[str, Any]]:
        """Papers in an arXiv category submitted after `since`, newest first. Raises SourceDown."""
        ...


def _clean(text: str | None, limit: int) -> str:
    return " ".join((text or "").split())[:limit]


def parse_feed(xml: str) -> list[dict[str, Any]]:
    out = []
    for e in ET.fromstring(xml).findall("a:entry", ATOM):
        url = (e.findtext("a:id", "", ATOM) or "").strip()
        aid = re.sub(r"v\d+$", "", url.rsplit("/abs/", 1)[-1])
        published = (e.findtext("a:published", "", ATOM) or "").replace("Z", "+00:00")
        out.append({"title": _clean(e.findtext("a:title", "", ATOM), 500),
                    "abstract": _clean(e.findtext("a:summary", "", ATOM), 6000),
                    "authors": [_clean(a.findtext("a:name", "", ATOM), 200) for a in e.findall("a:author", ATOM)][:30],
                    "arxiv_id": aid, "url": f"https://arxiv.org/abs/{aid}",
                    "doi": e.findtext("x:doi", None, ATOM), "published": published,
                    "year": int(published[:4]) if published[:4].isdigit() else None})
    return out


class ArxivSource:
    fake = False

    def __init__(self, transport: httpx.BaseTransport | None = None, sleep: Callable[[float], None] = time.sleep) -> None:
        self._http = httpx.Client(base_url="https://export.arxiv.org", transport=transport, timeout=30.0,
                                  headers={"User-Agent": "Agora-RaceRadar"}, follow_redirects=False)
        self._sleep, self._asked = sleep, False
        self.cut_short: set[str] = set()

    def fetch(self, category: str, since: datetime) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for page in range(MAX_PAGES):
            if self._asked:  # between any two requests, so between subject areas too
                self._sleep(PAUSE_SECONDS)
            self._asked = True
            try:
                r = self._http.get("/api/query", params={
                    "search_query": f"cat:{category}", "start": page * PAGE, "max_results": PAGE,
                    "sortBy": "submittedDate", "sortOrder": "descending"})
                r.raise_for_status()
                papers = parse_feed(r.text)
            except (httpx.HTTPError, ET.ParseError) as exc:
                raise SourceDown(type(exc).__name__) from exc
            fresh = [p for p in papers if p["published"] and datetime.fromisoformat(p["published"]) > since]
            out.extend(fresh)
            if len(fresh) < PAGE:
                self.cut_short.discard(category)
                break
        else:
            self.cut_short.add(category)
        return out


class LocalSource:
    fake = True
    cut_short: ClassVar[set[str]] = set()

    def fetch(self, category: str, since: datetime) -> list[dict[str, Any]]:
        from agora.modules.integrations import api as integrations

        return integrations.new_arxiv_papers(category, since)


class FakeSource:
    fake = True

    def __init__(self, papers: dict[str, list[dict[str, Any]]] | None = None, down: bool = False) -> None:
        self.cut_short: set[str] = set()
        self.papers, self.down, self.calls = papers or {}, down, []  # type: ignore[var-annotated]

    def fetch(self, category: str, since: datetime) -> list[dict[str, Any]]:
        self.calls.append((category, since))
        if self.down:
            raise SourceDown("test")
        return list(self.papers.get(category, []))


_override: PreprintSource | None = None


def set_source(source: PreprintSource | None) -> None:
    global _override
    _override = source


def get_source() -> PreprintSource:
    if _override is not None:
        return _override
    return ArxivSource() if os.environ.get("AGORA_INTEGRATIONS_LIVE", "") == "1" else LocalSource()
