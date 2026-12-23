"""Places in the list for people from another field (both rankers).

Cross-field introductions used to be a bonus in every score (`ranking.DEFAULT_WEIGHTS["cross"]`), which put
strangers from any other field above near-twins. They now have places instead: every block of five (1-5, 6-10, ...)
holds at least one person who shares no field label with the viewer. A block that has one already is left alone;
otherwise its last place goes to the person from another field whose work is most similar, and the others move down.

Only people the ranker already looked at, with real text similarity (above the model's floor: "another field" alone is
no reason to meet). Nobody without field labels counts, and a viewer without any gets no such places. A member who
said they want to look within or close to their own field (answers.py, distance 1 or 2) gets none either.

`AGORA_MATCHING_CROSS_FIELD=bonus` goes back to the old score bonus (classic ranking) and no kept places.
"""
from __future__ import annotations

import os
from collections.abc import Callable
from typing import TypeVar

CROSS_ENV = "AGORA_MATCHING_CROSS_FIELD"
BLOCK = 5
OTHER_FIELD = 0.99  # ranking.cross_field at or above this: no field label in common

T = TypeVar("T")


def places() -> bool:
    """True: other fields get places. False: the old score bonus."""
    return os.environ.get(CROSS_ENV, "").strip().lower() != "bonus"


def wanted(distance: int | None) -> bool:
    return places() and distance not in (1, 2)


def place(picks: list[T], candidates: list[T], limit: int, is_other: Callable[[T], bool],
          allowed: Callable[[T], bool] = lambda _x: True) -> list[T]:
    """`picks` (the list in display order) with one other-field person in every full block of BLOCK places.
    `candidates`: other-field people, best first. Never longer than `limit`; nobody appears twice."""
    out = list(picks[:limit])
    for start in range(0, limit - BLOCK + 1, BLOCK):
        last = start + BLOCK - 1
        if len(out) < last or any(is_other(x) for x in out[start:last + 1]):
            continue  # a list this short shows everybody anyway
        before = out[:start]
        found = next((c for c in candidates if c not in before and allowed(c)), None)
        if found is None:
            break
        out = [x for x in out if x != found]  # further down the list already: moves up
        out.insert(last, found)
    return out[:limit]
