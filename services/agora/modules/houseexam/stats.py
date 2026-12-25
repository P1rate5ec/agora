"""Pure statistics for House Exam. Everything is deterministic: the same scores always give the same words.

- One run: the average score with a 95% Wilson interval. A bootstrap of "5 out of 5" says "exactly 100%", which no
  five questions can show; Wilson stays honest at the ends and for few questions.
- Two runs: per-question differences on the questions both runs answered. A verdict needs BOTH a paired bootstrap
  interval that excludes zero AND a sign-flip test (exact up to 14 changed questions) at 5%. The second one stops the
  bootstrap from calling a result "clear" on a handful of questions.
"""
from __future__ import annotations

import itertools
import math
import random
from collections.abc import Sequence

MIN_ITEMS = 5
ALPHA = 0.05
_Z = 1.959964


def score_interval(scores: Sequence[float]) -> tuple[float, float, float]:
    """(mean, low, high). For partial marks between 0 and 1 the interval is a little wider than needed, never too narrow."""
    n = len(scores)
    if not n:
        return 0.0, 0.0, 1.0
    p = sum(scores) / n
    d = 1 + _Z * _Z / n
    mid = (p + _Z * _Z / (2 * n)) / d
    half = _Z * math.sqrt(max(0.0, p * (1 - p)) / n + _Z * _Z / (4 * n * n)) / d
    return p, max(0.0, min(p, mid - half)), min(1.0, max(p, mid + half))


def bootstrap_ci(scores: Sequence[float], n: int = 1000, alpha: float = ALPHA, seed: int = 7) -> tuple[float, float, float]:
    """Percentile bootstrap of the mean: (mean, low, high)."""
    if not scores:
        return 0.0, 0.0, 0.0
    rng = random.Random(seed)
    k = len(scores)
    means = sorted(sum(rng.choices(scores, k=k)) / k for _ in range(n))
    lo, hi = means[int(alpha / 2 * n)], means[min(n - 1, int((1 - alpha / 2) * n))]
    return sum(scores) / k, lo, hi


def paired_diff_ci(a: dict[str, float], b: dict[str, float], n: int = 2000, seed: int = 11) -> tuple[float, float, float]:
    diffs = [b[i] - a[i] for i in sorted(set(a) & set(b))]
    return bootstrap_ci(diffs, n=n, seed=seed)


def sign_flip_p(diffs: Sequence[float], draws: int = 10_000, seed: int = 13) -> float:
    """Two-sided p-value: how often chance alone (each difference equally likely either way round) gives an average
    difference at least this large. Exact for up to 14 questions that differ, otherwise a fixed-seed simulation."""
    d = [x for x in diffs if abs(x) > 1e-12]
    if not d:
        return 1.0
    seen = abs(sum(d)) - 1e-9
    if len(d) <= 14:
        hits = sum(abs(sum(s * x for s, x in zip(signs, d, strict=True))) >= seen
                   for signs in itertools.product((1, -1), repeat=len(d)))
        return hits / 2 ** len(d)
    rng = random.Random(seed)
    hits = sum(abs(sum(x if rng.random() < 0.5 else -x for x in d)) >= seen for _ in range(draws))
    return (hits + 1) / (draws + 1)


def decide(current: dict[str, float], candidate: dict[str, float], min_items: int = MIN_ITEMS) -> dict:
    """switch / do_not_switch / inconclusive from paired per-item scores (item_id -> score), with the reason."""
    common = sorted(set(current) & set(candidate))
    mean, lo, hi = paired_diff_ci(current, candidate)
    p = sign_flip_p([candidate[i] - current[i] for i in common])
    verdict, reason = "inconclusive", "unclear"
    if len(common) < min_items:
        reason = "too_few_items"
    elif p <= ALPHA and (lo > 0 or hi < 0):
        verdict, reason = ("switch" if mean > 0 else "do_not_switch"), "clear"
    changed = [{"item_id": i, "current": current[i], "candidate": candidate[i]}
               for i in common if (current[i] >= 0.5) != (candidate[i] >= 0.5)]
    return {"verdict": verdict, "reason": reason, "mean_diff": mean, "ci": [lo, hi], "p_value": round(p, 4),
            "items_compared": len(common), "min_items": min_items,
            "better": sum(candidate[i] > current[i] for i in common),
            "worse": sum(candidate[i] < current[i] for i in common), "changed": changed}
