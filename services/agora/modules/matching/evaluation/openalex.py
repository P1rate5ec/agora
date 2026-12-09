"""Build an evaluation dataset from a dense OpenAlex slice, through the repo's OpenAlex client.

Never runs in tests (tests inject `httpx.MockTransport`). Polite by construction:
- every response is cached on disk (default `~/.cache/agora-matching-eval/http`, outside git); a re-run reads
  the cache and sends nothing (`offline=True` refuses any request the cache cannot answer);
- at most one request per `min_interval` seconds (default 0.2 s, half of OpenAlex's 10/s limit);
- 429/5xx are retried with backoff (Retry-After honoured); a refused connection (proxy 403) or a 403 from
  OpenAlex stops the build at once (no retry, no workaround);
- `mailto` (contact address) and `api_key` come from settings when present and are added at the transport, so
  they are never written into the cache.
Stored: public bibliographic data only (work id, DOI, title, abstract, year, topics, co-author keys) and each
author's OpenAlex id / ORCID iD. No names, affiliations or e-mail addresses.
"""
from __future__ import annotations

import hashlib
import json
import os
import ssl
import time
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from agora.modules.integrations.clients import OpenAlexClient

from .dataset import Dataset, dataset_from_dict

DEFAULT_HOME = Path.home() / ".cache" / "agora-matching-eval"  # outside git; change with --cache-dir / --out
SECRET_PARAMS = ("api_key", "mailto")
WORK_FIELDS = ("doi", "title", "abstract", "year", "topics", "coauthor_keys")


class HostBlocked(RuntimeError):
    """The host refused us (proxy policy or HTTP 403). Do not retry or route around it."""


class CacheMiss(RuntimeError):
    pass


def default_inner_transport() -> httpx.BaseTransport:
    """Plain transport that honours the environment's HTTPS proxy and CA bundle (an explicit transport otherwise
    ignores them)."""
    cafile = os.environ.get("SSL_CERT_FILE") or os.environ.get("REQUESTS_CA_BUNDLE")
    verify: ssl.SSLContext | bool = ssl.create_default_context(cafile=cafile) if cafile else True
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or None
    return httpx.HTTPTransport(verify=verify, proxy=proxy)


class PoliteCachingTransport(httpx.BaseTransport):
    def __init__(self, cache_dir: str | Path, inner: httpx.BaseTransport | None = None, min_interval: float = 0.2,
                 mailto: str = "", api_key: str = "", max_retries: int = 3, offline: bool = False,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic) -> None:
        self.cache_dir = Path(cache_dir)
        self.inner = inner
        self.min_interval = min_interval
        self.extra = {k: v for k, v in (("mailto", mailto), ("api_key", api_key)) if v}
        self.max_retries = max_retries
        self.offline = offline
        self.sleep, self.clock = sleep, clock
        self._last = -1e9
        self.sent = 0
        self.cache_hits = 0

    @staticmethod
    def cache_key(url: httpx.URL) -> str:
        params = sorted((k, v) for k, v in url.params.multi_items() if k not in SECRET_PARAMS)
        clean = url.copy_with(params=params)
        return hashlib.sha256(str(clean).encode()).hexdigest()

    def _path(self, url: httpx.URL) -> Path:
        key = self.cache_key(url)
        return self.cache_dir / key[:2] / f"{key}.json"

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        path = self._path(request.url)
        if path.exists():
            self.cache_hits += 1
            return httpx.Response(200, content=json.loads(path.read_text("utf-8"))["body"].encode(), request=request,
                                  headers={"content-type": "application/json"})
        if self.offline:
            raise CacheMiss(f"not cached (offline): {request.url.copy_with(params=None)}")
        if self.inner is None:
            self.inner = default_inner_transport()
        url = request.url.copy_merge_params(self.extra) if self.extra else request.url
        out = httpx.Request(request.method, url, headers=request.headers)
        for attempt in range(self.max_retries + 1):
            wait = self._last + self.min_interval - self.clock()
            if wait > 0:
                self.sleep(wait)
            self._last = self.clock()
            self.sent += 1
            try:
                resp = self.inner.handle_request(out)
                resp.read()
            except httpx.ProxyError as exc:
                raise HostBlocked(f"{request.url.host} refused by the proxy ({exc}); the host must be allowed") from exc
            if resp.status_code == 403:
                raise HostBlocked(f"{request.url.host} answered 403 (host not allowed or API key refused)")
            if (resp.status_code == 429 or resp.status_code >= 500) and attempt < self.max_retries:
                ra = resp.headers.get("retry-after", "")
                self.sleep(float(ra) if ra.replace(".", "", 1).isdigit() else 2.0 ** (attempt + 1))
                continue
            break
        if resp.status_code == 200:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            clean = request.url.copy_with(params=[(k, v) for k, v in request.url.params.multi_items()
                                                  if k not in SECRET_PARAMS])
            tmp.write_text(json.dumps({"url": str(clean), "fetched_at": datetime.now(UTC).isoformat(),
                                       "body": resp.text}), "utf-8")
            tmp.replace(path)
        return httpx.Response(resp.status_code, content=resp.content, request=request,
                              headers={"content-type": resp.headers.get("content-type", "application/json")})


class SliceClient(OpenAlexClient):
    """The integrations OpenAlex client (same base URL, User-Agent, parsing and `fetch_works`) plus list queries."""

    def get_json(self, path: str, **params: Any) -> dict[str, Any]:
        return self._get(path, **params).json()


def contact_settings() -> tuple[str, str]:
    """(mailto, api_key) from settings fields when they exist (the API key field comes from the integrations
    module); empty otherwise. No extra environment variables: the CLI's --mailto covers the contact address."""
    from agora.core.config import get_settings

    s = get_settings()
    mailto = next((str(v) for n in ("openalex_mailto", "openalex_email", "contact_email")
                   if (v := getattr(s, n, "") or "")), "")
    return mailto, str(getattr(s, "openalex_api_key", "") or "")


def _tail(x: str | None) -> str:
    return (x or "").rsplit("/", 1)[-1]


def _orcid(x: str | None) -> str:
    return (x or "").replace("https://orcid.org/", "")


def resolve_topics(client: SliceClient, terms: list[str], per_term: int) -> list[dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for term in terms:
        for t in client.get_json("/topics", search=term, **{"per-page": per_term}).get("results", [])[:per_term]:
            tid = _tail(t.get("id"))
            if tid and tid not in out:
                out[tid] = {"id": tid, "name": t.get("display_name", ""),
                            "field": (t.get("field") or {}).get("display_name", "")}
    return list(out.values())


def build_openalex_dataset(client: SliceClient, terms: list[str], years: tuple[int, int], n_authors: int = 300,
                           topic_ids: list[str] | None = None, topics_per_term: int = 3, seed_pages: int = 10,
                           max_team_seed: int = 25, min_slice_works: int = 2, horizon: int = 2,
                           log: Callable[[str], None] = print) -> Dataset:
    """Dense slice: the `n_authors` people with the most works (small teams only) in the slice's topics and years,
    each with every work OpenAlex lists for them (up to the client's page limit)."""
    topics = ([{"id": t, "name": "", "field": ""} for t in topic_ids] if topic_ids
              else resolve_topics(client, terms, topics_per_term))
    if not topics:
        raise RuntimeError("no OpenAlex topics resolved for the slice")
    log(f"topics: {', '.join(t['id'] + (' ' + t['name'] if t['name'] else '') for t in topics)}")
    flt = f"primary_topic.id:{'|'.join(t['id'] for t in topics)},publication_year:{years[0]}-{years[1]}"
    counts: Counter[str] = Counter()
    orcids: dict[str, str] = {}
    cursor: str | None = "*"
    seed_works = 0
    for _ in range(seed_pages):
        if not cursor:
            break
        data = client.get_json("/works", filter=flt, select="id,publication_year,authorships", cursor=cursor,
                               **{"per-page": 200})
        for w in data.get("results", []):
            seed_works += 1
            auths = w.get("authorships") or []
            if len(auths) > max_team_seed:
                continue
            for a in auths:
                au = a.get("author") or {}
                if aid := _tail(au.get("id")):
                    counts[aid] += 1
                    if au.get("orcid"):
                        orcids[aid] = _orcid(au["orcid"])
        cursor = (data.get("meta") or {}).get("next_cursor")
    chosen = [a for a, n in sorted(counts.items(), key=lambda x: (-x[1], x[0])) if n >= min_slice_works][:n_authors]
    log(f"seed works: {seed_works}; authors seen: {len(counts)}; chosen: {len(chosen)}")
    authors, failed = [], 0
    for i, aid in enumerate(chosen, 1):
        try:
            works = client.fetch_works(aid)
        except HostBlocked:
            raise
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            failed += 1
            log(f"  {aid}: skipped ({type(exc).__name__})")
            continue
        slim = [{"id": w.get("external_id", ""), **{k: w.get(k) for k in WORK_FIELDS}} for w in works]
        authors.append({"id": aid, "keys": [aid] + ([orcids[aid]] if aid in orcids else []), "works": slim})
        if i % 25 == 0:
            log(f"  fetched {i}/{len(chosen)} authors")
    meta = {"source": "openalex", "synthetic": False, "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "slice": f"OpenAlex primary topics {', '.join(t['name'] or t['id'] for t in topics)}; "
                     f"seed years {years[0]}-{years[1]}; top {len(authors)} authors by slice works",
            "topics": topics, "seed_years": list(years), "seed_works": seed_works, "authors_failed": failed,
            "cutoff_hint": years[1] - horizon + 1, "horizon_hint": horizon,
            "client": "agora.modules.integrations.clients.OpenAlexClient",
            "data": "public bibliographic data only: work ids, DOIs, titles, abstracts, years, topics, co-author keys"}
    return dataset_from_dict({"meta": meta, "authors": authors})
