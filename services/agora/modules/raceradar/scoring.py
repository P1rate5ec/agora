"""How close two tag sets are. Internal only: no score or count is ever returned to a client."""
from __future__ import annotations

import math

PREPRINT_THRESHOLD = 0.27
PREPRINT_MIN_SHARED = 8  # distinct words
OVERLAP_THRESHOLD = 0.36
OVERLAP_MIN_SHARED = 14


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
    return 0.75 * w + 0.25 * _cos(pairs_a, pairs_b)


def close(words_a: set[str], pairs_a: set[str], words_b: set[str], pairs_b: set[str], threshold: float,
          min_shared: int) -> float:
    """The score when the two are close enough, else 0."""
    if len(words_a & words_b) < min_shared:
        return 0.0
    s = score(words_a, pairs_a, words_b, pairs_b)
    return s if s >= threshold else 0.0
