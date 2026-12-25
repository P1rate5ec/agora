"""arXiv search for the paper bots, over `integrations.api.new_arxiv_papers`. No papers when it is unavailable.

arXiv lists a paper up to several days after its submission date, so callers look back `LOOKBACK` days and remember
what they already showed. Results are kept for a few minutes: groups that watch the same words share one request."""
from __future__ import annotations

import logging
import re
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from .base import clip

log = logging.getLogger("agora.bots")
LOOKBACK = timedelta(days=7)
CACHE_SECONDS, CACHE_MAX = 900, 256
_cache: dict[tuple[str, str], tuple[float, list[dict[str, Any]]]] = {}


def reset_cache() -> None:
    _cache.clear()


def _search(query: str, since: datetime) -> list[dict[str, Any]]:
    day = since.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    key = (query.lower(), day.date().isoformat())
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    from agora.modules.integrations.api import new_arxiv_papers

    found = list(new_arxiv_papers(query, since=day) or [])
    if found:  # an empty answer may be a failed request: ask again next time
        if len(_cache) >= CACHE_MAX:
            _cache.pop(min(_cache, key=lambda k: _cache[k][0]), None)
        _cache[key] = (time.monotonic(), found)
    return found


def fetch_papers(db: Session, keywords: list[str], categories: list[str], since: datetime) -> list[dict[str, Any]]:
    """[{id, title, url, summary}], newest first within each query, each paper once."""
    queries = ([" ".join(categories)] if categories else []) + list(keywords)
    out: dict[str, dict[str, Any]] = {}
    for q in queries:
        try:
            raw = _search(q, since)
        except Exception as exc:  # noqa: BLE001 - integrations off or failing
            log.warning("paper search unavailable (%s)", type(exc).__name__)
            continue
        for p in raw:
            pid = re.sub(r"v\d+$", "", str(p.get("arxiv_id") or p.get("id") or p.get("url") or p.get("title") or ""))
            if not pid or pid in out:
                continue
            url = str(p.get("url") or "")
            url = "https://" + url.split("://", 1)[1] if url.startswith("http://") else url
            out[pid] = {"id": pid, "title": clip(str(p.get("title", "")), 200), "url": url if url.startswith("https://") else "",
                        "summary": clip(str(p.get("abstract") or p.get("summary") or ""), 280)}
    return list(out.values())


def render(p: dict[str, Any]) -> str:
    # Paper text is untrusted; it is only ever posted as plain chat text, truncated, never fed to an LLM.
    line = f"**{p['title'].replace('*', '')}**"
    if p.get("url"):
        line += f" {p['url']}"
    if p.get("summary"):
        line += f"\n> {p['summary']}"
    return line
