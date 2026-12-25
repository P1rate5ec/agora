"""Outside links shown in a report are rebuilt from validated identifiers, never copied from a search answer."""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

_DOI = re.compile(r"^10\.\d{1,9}/[^\s<>\"'\\]{1,200}$")
_WORK = re.compile(r"^W\d{1,20}$")
_ORCID = re.compile(r"^https://orcid\.org/(\d{4}-\d{4}-\d{4}-\d{3}[\dX])$")
_AUTHOR = re.compile(r"^https://openalex\.org/(A\d{1,20})$")


def clean_doi(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    v = re.sub(r"^(https://(dx\.)?doi\.org/|doi:\s*)", "", value.strip(), flags=re.IGNORECASE)
    return v if _DOI.match(v) else None


def paper_url(doi: str | None, work_id: str) -> str | None:
    if doi:
        return "https://doi.org/" + quote(doi, safe="/():;.-_")
    return f"https://openalex.org/{work_id}" if _WORK.match(work_id or "") else None


def orcid_url(value: Any) -> str | None:
    return value if isinstance(value, str) and _ORCID.match(value) else None


def author_url(value: Any) -> str | None:
    return value if isinstance(value, str) and _AUTHOR.match(value) else None
