"""Small-sample statistics over raters: bootstrap interval, exact sign-flip test, agreement on repeated items."""
from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np

from . import rule

EXACT_UP_TO = 20  # raters: all 2^n sign patterns are tried up to here, a large random sample above


def interval(values: Sequence[float], alpha: float) -> tuple[float, float]:
    """Percentile bootstrap of the mean, resampling raters."""
    arr = np.asarray(values, dtype=float)
    rng = np.random.default_rng(rule.BOOTSTRAP_SEED)
    means = arr[rng.integers(0, len(arr), size=(rule.BOOTSTRAP_REPS, len(arr)))].mean(axis=1)
    return float(np.quantile(means, alpha / 2)), float(np.quantile(means, 1 - alpha / 2))


def sign_flip_p(diffs: Sequence[float]) -> float:
    """Two-sided: how often a mean at least this far from zero appears when each rater's difference could as well
    have had the opposite sign."""
    d = np.asarray(diffs, dtype=float)
    n = len(d)
    if n == 0:
        return 1.0
    seen = abs(d.sum()) - 1e-9
    if n <= EXACT_UP_TO:
        sums = np.zeros(1)
        for x in d:
            sums = np.concatenate([sums + x, sums - x])
    else:
        rng = np.random.default_rng(rule.BOOTSTRAP_SEED)
        sums = (rng.integers(0, 2, size=(200_000, n)) * 2 - 1) @ d
    return float(np.mean(np.abs(sums) >= seen))


def smallest_detectable(diffs: Sequence[float]) -> float:
    """Roughly the true difference this many raters would find 8 times in 10 at the 0.025 level."""
    n = len(diffs)
    return float(3.1 * np.std(diffs, ddof=1) / math.sqrt(n)) if n > 1 else float("nan")


def consistency(pairs: Sequence[tuple[int, int]]) -> dict[str, float | int | None]:
    """First and second answer (1-5) to the same person."""
    n = len(pairs)
    if not n:
        return {"pairs": 0, "exact": None, "within_one": None, "same_side": None, "weighted_kappa": None}
    a = np.array([p[0] for p in pairs], dtype=float)
    b = np.array([p[1] for p in pairs], dtype=float)
    observed = float(np.mean((a - b) ** 2))
    chance = float(np.mean((a[:, None] - b[None, :]) ** 2))
    return {"pairs": n, "exact": float(np.mean(a == b)), "within_one": float(np.mean(np.abs(a - b) <= 1)),
            "same_side": float(np.mean((a >= rule.USEFUL_FROM) == (b >= rule.USEFUL_FROM))),
            "weighted_kappa": 1.0 - observed / chance if chance else None}
