"""Employment records from ORCID's public API (v3.0, `GET /{iD}/employments`).

Anyone can add any employer to their own ORCID record, so an entry counts only when an ORGANISATION put it there
(`asserted_by_org`). Same switch as the research imports: the real client runs only with AGORA_INTEGRATIONS_LIVE=1;
otherwise a stand-in answers "no records", so this evidence never verifies."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

_DASHED = re.compile(r"^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$")
BASE_URL = "https://pub.orcid.org/v3.0"


@dataclass(frozen=True)
class Employment:
    organisation: str
    department: str = ""
    role: str = ""
    asserted_by_org: bool = False


class EmploymentClient(Protocol):
    def employments(self, orcid: str) -> list[Employment]: ...


def normalise(raw: str | None) -> str:
    """0000-0000-0000-000X from any usual spelling, or "" when the check digit is wrong."""
    s = re.sub(r"^https?://(www\.)?orcid\.org/", "", (raw or "").strip(), flags=re.IGNORECASE).upper().replace("-", "")
    if not re.fullmatch(r"\d{15}[\dX]", s):
        return ""
    total = 0
    for ch in s[:15]:
        total = (total + int(ch)) * 2
    check = (12 - total % 11) % 11
    if ("X" if check == 10 else str(check)) != s[15]:
        return ""
    return f"{s[:4]}-{s[4:8]}-{s[8:12]}-{s[12:]}"


class FakeOrcidEmploymentClient:
    """Tests and dev: canned records by iD, no network."""

    def __init__(self, records: dict[str, list[Employment]] | None = None) -> None:
        self.records = records or {}
        self.calls: list[str] = []

    def employments(self, orcid: str) -> list[Employment]:
        self.calls.append(orcid)
        return self.records.get(orcid, [])


class OrcidEmploymentClient:
    """The public API. No key is needed; nothing about the member but the iD itself is sent."""

    def __init__(self, transport: httpx.BaseTransport | None = None, timeout: float = 10.0) -> None:
        self._http = httpx.Client(transport=transport, timeout=timeout, follow_redirects=False,
                                  headers={"Accept": "application/json", "User-Agent": "Agora/0.1"})

    def employments(self, orcid: str) -> list[Employment]:
        if not _DASHED.match(orcid) or normalise(orcid) != orcid:  # never reaches the URL otherwise
            raise ValueError("not a valid ORCID iD")
        r = self._http.get(f"{BASE_URL}/{orcid}/employments")
        if r.status_code in (404, 409):  # no such record, or locked/deactivated
            return []
        r.raise_for_status()
        return parse(r.json(), orcid)


def _value(node: Any) -> str:
    if isinstance(node, dict):
        node = node.get("value")
    return str(node or "").strip()[:300]


def _by_org(source: dict[str, Any], orcid: str) -> bool:
    """True only when an organisation's client is the source and nobody asserted it on the person's own behalf."""
    if not ((source.get("source-client-id") or {}).get("path") or "").strip() or source.get("source-orcid"):
        return False
    return not source.get("assertion-origin-orcid")


def parse(data: Any, orcid: str) -> list[Employment]:
    """v3.0 shape: {"affiliation-group": [{"summaries": [{"employment-summary": {...}}]}]}. Odd parts are skipped."""
    out: list[Employment] = []
    for group in (data.get("affiliation-group") or []) if isinstance(data, dict) else []:
        for item in group.get("summaries") or []:
            s = item.get("employment-summary") or {}
            org = _value((s.get("organization") or {}).get("name"))
            if org:
                out.append(Employment(organisation=org, department=_value(s.get("department-name")),
                                      role=_value(s.get("role-title")), asserted_by_org=_by_org(s.get("source") or {}, orcid)))
    return out


_override: EmploymentClient | None = None


def set_client(client: EmploymentClient | None) -> None:
    global _override
    _override = client


def provider_mode() -> str:
    """"real" or "fake", for the production check of stand-ins."""
    return "real" if os.environ.get("AGORA_INTEGRATIONS_LIVE", "") == "1" else "fake"


def client() -> EmploymentClient:
    if _override is not None:
        return _override
    return OrcidEmploymentClient() if provider_mode() == "real" else FakeOrcidEmploymentClient()
