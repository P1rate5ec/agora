"""Do two entries describe the same oddity? Two gates, both must pass; no paid model is needed.

Gate 1, the facts: same thing studied, same thing measured, going the same way, no contradicting size, temperature
or similar. Opposite results never pass, however alike the sentences are.
Gate 2, the story: what was seen shares enough specific words, or (only when both members allowed it and the model
has a measured threshold) the two texts are close in meaning.
Thresholds and word lists were tuned on tests/anomaly/fixtures/pairs.json; the README reports the numbers on
pairs_unseen.json, which was written afterwards and never tuned on."""
from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from . import normalise as nz
from . import signature as sg
from .signature import Signature

# Directions that can be two people's names for the same thing. Every other pair (up/down first of all) fails.
_ALIKE = {frozenset(p) for p in (("up", "appeared"), ("down", "missing"), ("flat", "missing"))}
SYSTEM_MIN = 0.5
QUANTITY_MIN = 0.5
STORY_MIN = 0.4  # word overlap of what was seen
STORY_ALONE = 0.6  # the same when the two sets of conditions have nothing in common
STORY_BARE = 0.5  # neither said more than "this quantity went up": the facts and the total have to carry it
SAME_NAME = 0.6  # both name the same specific material, organism or program
TOTAL_MIN = 0.55
SIZE_RATIO_MAX = 5.0
_WEIGHTS = {"system": 0.25, "method": 0.1, "quantity": 0.25, "story": 0.3, "conditions": 0.1}
# How far apart the closest values may be: a difference for temperature (K, share) and pH, a ratio for the rest.
_RATIO_DIMS = {"pressure": 10.0, "field": 10.0, "molar": 10.0, "mass_per_volume": 10.0, "dose": 10.0, "voltage": 10.0}

# Cosine that two texts with the same facts must reach, per embedding model (id = "<model>@<dimensions>"). Measured with
# `python -m agora.modules.anomaly.evaluate`. A model that is not listed is not used, whatever it returns.
MEANING_MIN: dict[str, float] = {
    "nomic-ai/nomic-embed-text-v1.5@256": 0.93,  # hardest near miss that passes gate 1: 0.912; unrelated: 0.787 at most
}


@dataclass
class Result:
    match: bool = False
    failed: str = ""  # the first check that failed
    parts: dict[str, float] = field(default_factory=dict)
    total: float = 0.0

    def same(self) -> list[str]:
        """What to tell the two members, in facets only: never a score, never a word."""
        out = ["system", "quantity", "direction"]
        out += [k for k, least in (("method", 0.5), ("conditions", 0.5), ("size", 0.5)) if self.parts.get(k, 0) >= least]
        return out


def model_id(embedder: Any) -> str:
    """"" for the word-hashing stand-in: it only counts shared words, which gate 2 already does better."""
    name = getattr(embedder, "model_name", "")
    return f"{name}@{embedder.dim}" if name else ""


def meaning_min(mid: str) -> float | None:
    """The threshold for this model, or None when it has not been measured (then meaning is not used)."""
    if not mid:
        return None
    env = os.environ.get("AGORA_ANOMALY_THRESHOLD", "").strip()
    return float(env) if env else MEANING_MIN.get(mid)


def overlap(a: Signature, b: Signature, facet: str) -> float:
    """Between the share of the shorter list and the cosine, so one extra word on one side costs little. For what was
    studied and measured, the other names a member gave count as well."""
    x, y = a.words[facet], b.words[facet]
    if not x or not y:
        return 0.0
    named = facet in ("system", "quantity")
    p = len(x & (y | b.words["also"] if named else y)) / len(x)
    q = len(y & (x | a.words["also"] if named else x)) / len(y)
    return (max(p, q) + math.sqrt(p * q)) / 2


@lru_cache(maxsize=2)
def _contrasts(scrambled: bool) -> tuple[tuple[str, str], ...]:
    pairs = sg.contrasts()
    return tuple((sg.scramble(x), sg.scramble(y)) for x, y in pairs) if scrambled else pairs


@lru_cache(maxsize=2)
def _broad(scrambled: bool) -> frozenset[str]:
    """Names too wide to stand for the same system by themselves (two mouse studies are not one system)."""
    names = frozenset(nz.vocabulary()["broad_names"])
    return frozenset(map(sg.scramble, names)) if scrambled else names


def _contrary(a: Signature, b: Signature) -> bool:
    """One says wild type where the other says knockout."""
    wa = a.words["system"] | a.words["conditions"]
    wb = b.words["system"] | b.words["conditions"]
    for x, y in _contrasts(a.scrambled):
        for p, q in ((x, y), (y, x)):
            if p in wa and q not in wa and q in wb and p not in wb:
                return True
    return False


def _swapped(a: Signature, b: Signature, facet: str) -> bool:
    """Each side names something the other one never mentions: "CD8 T cells" and "CD4 T cells", "staghorn coral" and
    "brain coral". That may only be two wordings, but a wrong introduction costs more than a missed one."""
    x, y = a.words[facet], b.words[facet]
    return bool(x - y - frozenset().union(*b.words.values())) and bool(y - x - frozenset().union(*a.words.values()))


def _numbers_clash(a: Signature, b: Signature) -> bool:
    for dim in a.numbers.keys() & b.numbers.keys():
        pairs = [(x, y) for x in a.numbers[dim] for y in b.numbers[dim]]
        if dim == "temperature":
            if min(abs(x - y) - max(15.0, 0.1 * (x + y) / 2) for x, y in pairs) > 0:
                return True
        elif dim == "ph":
            if min(abs(x - y) for x, y in pairs) > 1.5:
                return True
        elif dim in _RATIO_DIMS:
            known = [max(abs(x), abs(y)) / min(abs(x), abs(y)) for x, y in pairs if x and y]
            if known and min(known) > _RATIO_DIMS[dim]:
                return True
    return False


def _size(a: Signature, b: Signature) -> float | None:
    """1 = same size, 0 = more than SIZE_RATIO_MAX apart, None = cannot be compared."""
    if a.turned != b.turned and "opposite" in (a.turned, b.turned):
        return None
    if "ratio" in a.size and "ratio" in b.size:
        x, y = a.size["ratio"], b.size["ratio"]
    elif a.size.get("dim") and a.size.get("dim") == b.size.get("dim"):
        x, y = a.size["value"], b.size["value"]
    else:
        return None
    if x <= 0 or y <= 0:
        return None
    return max(0.0, 1 - math.log(max(x, y) / min(x, y)) / math.log(SIZE_RATIO_MAX))


def _story(a: Signature, b: Signature) -> float:
    """How much of what each one saw (beyond the setup, which gate 1 compares) appears anywhere in the other."""
    shares: list[float] = []
    for p, q in ((a, b), (b, a)):
        own = p.words["observed"] - p.words["system"] - p.words["method"] - p.words["quantity"]
        everything = frozenset().union(*q.words.values())
        if not own:
            continue
        shares.append(len(own & everything) / len(own))
    return sum(shares) / len(shares) if shares else STORY_BARE


def compare(a: Signature, b: Signature, cosine: float | None = None, cosine_min: float | None = None) -> Result:
    """`cosine` of the two texts and the threshold of the model that made them, when both members allowed it."""
    if a.scrambled != b.scrambled:
        a, b = sg.scrambled(a), sg.scrambled(b)
    r = Result()
    p = r.parts
    p["system"] = overlap(a, b, "system")
    same_name = bool((a.names & b.names) - _broad(a.scrambled))
    if same_name:
        p["system"] = max(p["system"], SAME_NAME)
    p["method"] = overlap(a, b, "method")
    p["quantity"] = overlap(a, b, "quantity")
    p["conditions"] = overlap(a, b, "conditions")
    p["story"] = _story(a, b)
    size = _size(a, b)
    if size is not None:
        p["size"] = size
    r.total = sum(w * p[k] for k, w in _WEIGHTS.items())
    opposite = a.direction != b.direction and frozenset((a.direction, b.direction)) not in _ALIKE
    against = a.direction not in ("up", "down") and a.points * b.points < 0
    # "daf-16 worms" and "daf-2 worms", LiFePO4 and LiCoO2: each side names something the other does not
    other_name = bool(a.names - b.names - b.words["also"]) and bool(b.names - a.names - a.words["also"])
    if opposite or against:
        r.failed = "direction"
    elif other_name or p["system"] < SYSTEM_MIN:
        r.failed = "system"
    elif a.agents and b.agents and not a.agents & b.agents:
        r.failed = "conditions"
    elif _swapped(a, b, "quantity") or (_swapped(a, b, "system") and not same_name):
        r.failed = "swapped"
    elif _contrary(a, b):
        r.failed = "contrast"
    elif p["quantity"] < QUANTITY_MIN:
        r.failed = "quantity"
    elif _numbers_clash(a, b):
        r.failed = "conditions"
    elif size == 0:
        r.failed = "size"
    elif cosine is not None and cosine_min is not None and cosine >= cosine_min:
        r.match = True
    elif p["story"] < (STORY_MIN if p["conditions"] or not (a.words["conditions"] and b.words["conditions"]) else STORY_ALONE):
        r.failed = "story"
    elif r.total < TOTAL_MIN:
        r.failed = "total"
    else:
        r.match = True
    return r
