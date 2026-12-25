"""Read and check the profiles file (public or consented information only).

    {"meta": {"synthetic": false},
     "people": [{"id": "p01", "name": "...", "basis": "consented" | "public", "rater": true,
                 "may_be_shown": false, "keys": ["<ORCID iD or author id>"], "knows": ["p07"],
                 "career_stage": "", "affiliation": "", "bio": "", "fields": [], "methods": [], "topics": [],
                 "open_questions": [], "languages": [], "goals": [],
                 "works": [{"title": "", "abstract": "", "year": 2024, "topics": [{"name": "", "field": ""}],
                            "coauthor_keys": ["..."]}]}]}
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

BASES = ("public", "consented")
LIST_FIELDS = ("fields", "methods", "topics", "open_questions", "languages", "goals")
TEXT_FIELDS = ("name", "career_stage", "affiliation", "bio")
_EMAIL = re.compile(r"[^\s@<>()\[\]]+@[^\s@<>()\[\]]+\.[^\s@<>()\[\]]+")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]")


class ProfileError(ValueError):
    pass


def clean(value: object) -> str:
    """Plain text: no control or direction-override characters, no e-mail addresses (nobody is to be contacted)."""
    return _EMAIL.sub("[removed]", _CONTROL.sub(" ", str(value or ""))).strip()


@dataclass
class Person:
    id: str
    basis: str
    rater: bool
    may_be_shown: bool
    keys: set[str]
    knows: set[str]
    works: list[dict[str, Any]]
    text: dict[str, str] = field(default_factory=dict)
    lists: dict[str, list[str]] = field(default_factory=dict)

    @property
    def name(self) -> str:
        return self.text["name"]

    def profile(self) -> dict[str, Any]:
        """In the shape the profile module hands to matching."""
        return {"user_id": self.id, "display_name": self.name, "bio": self.text["bio"],
                "career_stage": self.text["career_stage"], **self.lists}


@dataclass
class Community:
    meta: dict[str, Any]
    people: dict[str, Person]

    @property
    def synthetic(self) -> bool:
        return self.meta.get("synthetic") is True

    @property
    def raters(self) -> list[Person]:
        return [p for p in self.people.values() if p.rater]


def _work(raw: dict[str, Any]) -> dict[str, Any]:
    return {"title": clean(raw.get("title")), "abstract": clean(raw.get("abstract")), "year": raw.get("year"),
            "topics": [{"name": clean(t.get("name")), "field": clean(t.get("field"))}
                       for t in raw.get("topics") or [] if isinstance(t, dict)],
            "coauthor_keys": [str(k).strip() for k in raw.get("coauthor_keys") or [] if str(k).strip()],
            "unverified": raw.get("unverified") is True}


def parse(raw: dict[str, Any]) -> Community:
    people: dict[str, Person] = {}
    for i, p in enumerate(raw.get("people") or []):
        pid = str(p.get("id") or "").strip()
        where = pid or f"entry {i + 1}"
        if not pid or len(pid) > 36 or pid in people:
            raise ProfileError(f"{where}: every person needs a unique id of at most 36 characters")
        if not clean(p.get("name")):
            raise ProfileError(f"{where}: name is missing")
        basis, rater = p.get("basis"), p.get("rater") is True
        if basis not in BASES:
            raise ProfileError(f"{where}: basis must be one of {', '.join(BASES)}")
        if rater and basis != "consented":
            raise ProfileError(f"{where}: a rater's profile needs basis \"consented\"")
        lists = {}
        for k in LIST_FIELDS:
            v = p.get(k) or []
            if not isinstance(v, list):
                raise ProfileError(f"{where}: {k} must be a list")
            lists[k] = [c for x in v if (c := clean(x))]
        people[pid] = Person(
            id=pid, basis=basis, rater=rater, may_be_shown=p.get("may_be_shown") is True if rater else True,
            keys={str(k).strip() for k in p.get("keys") or [] if str(k).strip()},
            knows={str(k) for k in p.get("knows") or []},
            works=[_work(w) for w in p.get("works") or [] if isinstance(w, dict)],
            text={k: clean(p.get(k)) for k in TEXT_FIELDS}, lists=lists)
    community = Community(meta=dict(raw.get("meta") or {}), people=people)
    if not community.raters:
        raise ProfileError("no raters: mark at least one person with \"rater\": true")
    return community


def load(path: str | Path) -> Community:
    return parse(json.loads(Path(path).read_text(encoding="utf-8")))
