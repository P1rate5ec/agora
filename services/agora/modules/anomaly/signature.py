"""What two entries are compared by: a small structured summary of one entry.

Built on the server for ordinary entries. For "scrambled words only" entries the browser builds the same thing and
replaces every word by a code (`scramble`), so the server never receives the sentences. A code hides a word from
someone reading the database, not from someone who tries a whole dictionary: say so wherever the mode is offered."""
from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field, replace
from functools import lru_cache
from typing import Any

from . import normalise as nz

VERSION = 1
DIRECTIONS = ("up", "down", "appeared", "missing", "flat", "shifted", "unstable", "other")
FACETS = ("system", "method", "quantity", "observed", "conditions", "also")  # also = other names for system and quantity
# What people (and older entries) write instead of the choices in the form.
_ALIASES = {"higher": "up", "increase": "up", "increased": "up", "more": "up", "lower": "down", "decrease": "down",
            "decreased": "down", "less": "down", "absent": "missing", "none": "missing", "present": "appeared",
            "new": "appeared", "unchanged": "flat", "no change": "flat", "shift": "shifted", "noisy": "unstable"}


@dataclass(frozen=True)
class Signature:
    direction: str
    words: dict[str, frozenset[str]]  # by facet
    names: frozenset[str] = frozenset()  # words of `system` that name one material, organism or model
    agents: frozenset[str] = frozenset()  # the same for `conditions`: "p38 inhibitor" is not "MEK1 inhibitor"
    points: int = 0  # which way the description points (only used when the direction is not up or down)
    # The quantity was the inverse of a known one, so the direction was flipped: "" no, "reciprocal" (conductance for
    # resistance, sizes still compare), "opposite" (death for survival, sizes do not).
    turned: str = ""
    size: dict[str, Any] = field(default_factory=dict)  # {"ratio": |log2|} or {"dim": ..., "value": ...} or {}
    numbers: dict[str, tuple[float, ...]] = field(default_factory=dict)
    scrambled: bool = False


def direction_of(text: str) -> str:
    t = " ".join((text or "").lower().split())
    return t if t in DIRECTIONS else _ALIASES.get(t, "other")


@lru_cache(maxsize=1)
def _inverse() -> dict[str, tuple[str, str]]:
    """{word: (the quantity it is turned into, how)}"""
    return {"".join(nz.words(nz.fold(row[1]))): ("".join(nz.words(nz.fold(row[0]))), row[2] if len(row) > 2 else "opposite")
            for row in nz.vocabulary()["inverse"]}


@lru_cache(maxsize=1)
def contrasts() -> tuple[tuple[str, str], ...]:
    return tuple(("".join(nz.words(nz.fold(a))), "".join(nz.words(nz.fold(b)))) for a, b in nz.vocabulary()["contrast"])


_RATIO = re.compile(r"([0-9]+(?:\.[0-9]+)?) ?(?:x|fold|times|time)\b")
_FACTOR = re.compile(r"\bfactor (?:of )?([0-9]+(?:\.[0-9]+)?)")
_PERCENT = re.compile(r"([0-9]+(?:\.[0-9]+)?) ?(?:%|percent|per cent)")


def _from_percent(p: float, direction: str) -> float:
    if direction == "down" and p < 100:
        return -math.log2(1 - p / 100)
    return math.log2(1 + p / 100)


def _ratio(text: str, direction: str, percent: bool) -> float | None:
    v = nz.vocabulary()
    t = re.sub(r"([0-9])-([a-z])", r"\1 \2", text)
    m = _PERCENT.search(t) if percent else None
    if m:
        return _from_percent(float(m[1]), direction)
    m = _RATIO.search(t) or _FACTOR.search(t)
    if m and float(m[1]) > 0:
        return abs(math.log2(float(m[1])))
    toks = re.findall(r"[a-z]+", t)
    for i, w in enumerate(toks):
        nxt = toks[i + 1] if i + 1 < len(toks) else ""
        if w in v["sizes"]:
            return math.log2(v["sizes"][w])
        if w in v["numbers"] and nxt in ("times", "fold") and v["numbers"][w] > 1:
            return math.log2(v["numbers"][w])
        if w in v["fractions"] and i and toks[i - 1] in ("a", "one"):
            share = v["fractions"][w]
            if i > 1 and toks[i - 2] == "to":  # "fell to a fifth"
                return math.log2(100 / share)
            return _from_percent(share, direction)
        if percent and w in v["numbers"] and nxt == "percent":
            return _from_percent(v["numbers"][w], direction)
    return None


def size_of(magnitude: str, observed: str, direction: str) -> dict[str, Any]:
    """How big the surprise was. A ratio may also be read from the description; other numbers there could mean anything."""
    mag = nz.fold(magnitude)
    r = _ratio(mag, direction, percent=True)
    if r is None:
        found, _ = nz.numbers(mag)
        for dim, vals in found.items():
            if dim != "temperature" and vals[0]:
                return {"dim": dim, "value": abs(vals[0])}
        r = _ratio(nz.fold(observed), direction, percent=False)
    return {"ratio": round(r, 4)} if r else {}


def build(d: dict[str, Any]) -> Signature:
    """The signature of an entry's fields (`descriptor` names of service.py)."""
    numbers: dict[str, list[float]] = {}
    words: dict[str, frozenset[str]] = {}
    points = 0
    for facet in FACETS:
        found, rest = nz.numbers(nz.fold(d.get("other_names" if facet == "also" else facet) or ""))
        if facet in ("system", "method", "conditions"):
            for dim, vals in found.items():
                numbers.setdefault(dim, []).extend(vals)
        toks, way, _flat = nz.meaning(rest, model_numbers=facet in ("system", "also"))
        words[facet] = frozenset(toks)
        if facet == "observed":
            points = way
    direction = direction_of(d.get("direction") or "")
    inv, turned = _inverse(), ""
    for w in sorted(words["quantity"]):
        if w in inv and not turned:
            words["quantity"] = words["quantity"] - {w} | {inv[w][0]}
            turned = inv[w][1]
    size = size_of(d.get("magnitude") or "", d.get("observed") or "", direction)
    if turned:
        direction = {"up": "down", "down": "up"}.get(direction, direction)
        points = -points
    known = set(nz.vocabulary()["names"])
    names = frozenset(w for w in words["system"] if w in known or (re.search(r"[0-9]", w) and re.search(r"[a-z]", w)))
    agents = frozenset(w for w in words["conditions"] if w in known or re.search(r"^[a-z]+[0-9]", w))
    return Signature(direction, words, names, agents, points, turned, size, {k: tuple(v) for k, v in numbers.items()})


def story_text(d: dict[str, Any]) -> str:
    """The text whose meaning is compared when both members allow it: no field labels, what was seen first."""
    return ". ".join(" ".join(str(d.get(k) or "").split()) for k in ("observed", "quantity", "expected", "conditions") if d.get(k))


# ---- scrambled words ----------------------------------------------------------------------------------------------

@lru_cache(maxsize=50_000)
def scramble(word: str) -> str:
    return hashlib.sha256(f"agora-anomaly-{VERSION}:{word}".encode()).hexdigest()[:20]


def scrambled(s: Signature) -> Signature:
    if s.scrambled:
        return s
    return replace(s, scrambled=True, names=frozenset(map(scramble, s.names)),
                   agents=frozenset(map(scramble, s.agents)),
                   words={k: frozenset(map(scramble, v)) for k, v in s.words.items()})


def to_json(s: Signature) -> dict[str, Any]:
    return {"version": VERSION, "direction": s.direction, "words": {k: sorted(v) for k, v in s.words.items()},
            "names": sorted(s.names), "agents": sorted(s.agents), "points": s.points, "turned": s.turned, "size": s.size,
            "numbers": {k: list(v) for k, v in s.numbers.items()}}


def from_json(d: dict[str, Any], scrambled_words: bool = True) -> Signature | None:
    """None when the entry was made with other word lists: its codes cannot be compared any more."""
    if d.get("version") != VERSION:
        return None
    return Signature(d["direction"], {f: frozenset(d["words"].get(f) or ()) for f in FACETS}, frozenset(d.get("names") or ()),
                     frozenset(d.get("agents") or ()), int(d.get("points") or 0), str(d.get("turned") or ""), dict(d.get("size") or {}),
                     {k: tuple(v) for k, v in (d.get("numbers") or {}).items()}, scrambled_words)
