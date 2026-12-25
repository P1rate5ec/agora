"""How close two tag sets are. Internal only: no score or count is ever returned to a client."""
from __future__ import annotations

import math
from collections.abc import Iterator

import numpy as np

PREPRINT_THRESHOLD = 0.27
PREPRINT_MIN_SHARED = 8  # distinct words
OVERLAP_THRESHOLD = 0.36
OVERLAP_MIN_SHARED = 14
WORD_WEIGHT, PAIR_WEIGHT = 0.75, 0.25


def _cos(a: set[str], b: set[str]) -> float:
    """Cosine of two sets, not punishing one side for being much longer than the other."""
    if not a or not b:
        return 0.0
    small, large = sorted((len(a), len(b)))
    return len(a & b) / math.sqrt(small * min(large, 2 * small))


def score(words_a: set[str], pairs_a: set[str], words_b: set[str], pairs_b: set[str]) -> float:
    w = _cos(words_a, words_b)
    if not pairs_a or not pairs_b:  # a keyword list, or a fingerprint from before word pairs
        return w
    return WORD_WEIGHT * w + PAIR_WEIGHT * _cos(pairs_a, pairs_b)


class _Shared:
    """How many tags one set shares with every other set at once (an index of who has which tag)."""

    def __init__(self, sets: list[set[str]]) -> None:
        have: dict[str, list[int]] = {}
        for i, tags in enumerate(sets):
            for t in tags:
                have.setdefault(t, []).append(i)
        self.sets = sets
        self.index = {t: np.array(ids, dtype=np.int32) for t, ids in have.items() if len(ids) > 1}
        self.size = np.array([len(s) for s in sets], dtype=float)

    def counts(self, i: int) -> np.ndarray:
        lists = [self.index[t] for t in self.sets[i] if t in self.index]
        return np.bincount(np.concatenate(lists) if lists else np.empty(0, np.int32), minlength=len(self.sets))

    def cosines(self, i: int, counts: np.ndarray) -> np.ndarray:
        small, large = np.minimum(self.size, self.size[i]), np.maximum(self.size, self.size[i])
        return counts / np.sqrt(np.maximum(small * np.minimum(large, 2 * small), 1))


def close_pairs(sets: list[tuple[set[str], set[str]]]) -> Iterator[tuple[int, list[int]]]:
    """(i, [later positions close to it]): the same answer as `close` on every two drafts, without a Python step for
    each two of them (a couple of thousand drafts take seconds)."""
    words, pairs = _Shared([w for w, _ in sets]), _Shared([p for _, p in sets])
    for i in range(len(sets)):
        shared = words.counts(i)
        w = words.cosines(i, shared)
        both = (pairs.size > 0) & (pairs.size[i] > 0)
        score_ = np.where(both, WORD_WEIGHT * w + PAIR_WEIGHT * pairs.cosines(i, pairs.counts(i)), w)
        found = np.nonzero((shared >= OVERLAP_MIN_SHARED) & (score_ >= OVERLAP_THRESHOLD))[0]
        later = [int(j) for j in found if j > i]
        if later:
            yield i, later


def close(words_a: set[str], pairs_a: set[str], words_b: set[str], pairs_b: set[str], threshold: float,
          min_shared: int) -> float:
    """The score when the two are close enough, else 0."""
    if len(words_a & words_b) < min_shared:
        return 0.0
    s = score(words_a, pairs_a, words_b, pairs_b)
    return s if s >= threshold else 0.0
