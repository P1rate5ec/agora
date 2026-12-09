"""Ranking metrics (binary relevance) and percentile bootstrap confidence intervals over queries."""
from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np


def recall_at(ranked: Sequence[str], positives: set[str], k: int) -> float:
    """Share of the positives found in the first k (denominator = all positives, so it is < 1 when |P| > k)."""
    if not positives:
        return 0.0
    return len(set(ranked[:k]) & positives) / len(positives)


def reciprocal_rank(ranked: Sequence[str], positives: set[str]) -> float:
    for i, x in enumerate(ranked, start=1):
        if x in positives:
            return 1.0 / i
    return 0.0


def ndcg_at(ranked: Sequence[str], positives: set[str], k: int) -> float:
    if not positives:
        return 0.0
    dcg = sum(1.0 / math.log2(i + 1) for i, x in enumerate(ranked[:k], start=1) if x in positives)
    ideal = sum(1.0 / math.log2(i + 1) for i in range(1, min(len(positives), k) + 1))
    return dcg / ideal


def mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs) if xs else float("nan")


def _percentile(sorted_xs: list[float], q: float) -> float:
    if not sorted_xs:
        return float("nan")
    pos = q * (len(sorted_xs) - 1)
    lo, hi = math.floor(pos), math.ceil(pos)
    return sorted_xs[lo] + (sorted_xs[hi] - sorted_xs[lo]) * (pos - lo)


def bootstrap_ci(values: Sequence[float], reps: int = 1000, seed: int = 0, alpha: float = 0.05) -> dict[str, float]:
    """Mean and percentile bootstrap interval, resampling queries with replacement. Deterministic for a seed."""
    n = len(values)
    if n == 0:
        return {"mean": float("nan"), "lo": float("nan"), "hi": float("nan"), "n": 0}
    arr = np.asarray(values, dtype=float)
    idx = np.random.default_rng(seed).integers(0, n, size=(max(1, reps), n))
    means = sorted(float(x) for x in arr[idx].mean(axis=1))
    return {"mean": float(arr.mean()), "lo": _percentile(means, alpha / 2), "hi": _percentile(means, 1 - alpha / 2),
            "n": n}


def paired_bootstrap(a: Sequence[float], b: Sequence[float], reps: int = 1000, seed: int = 0,
                     alpha: float = 0.05) -> dict[str, float]:
    """Interval for mean(a - b) over the same queries (a and b aligned by query)."""
    if len(a) != len(b):
        raise ValueError("paired bootstrap needs aligned per-query values")
    return bootstrap_ci([x - y for x, y in zip(a, b, strict=True)], reps=reps, seed=seed, alpha=alpha)


def summarize(per_query: dict[str, list[float]], reps: int, seed: int) -> dict[str, dict[str, float]]:
    return {m: bootstrap_ci(vals, reps=reps, seed=seed) for m, vals in per_query.items()}
