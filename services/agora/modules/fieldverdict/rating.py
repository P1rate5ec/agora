"""Pure Bradley-Terry ratings (MM algorithm, ties count half a win each way) with uncertainty by resampling judges."""
from __future__ import annotations

import math
import random
from collections.abc import Iterable, Sequence

Vote = tuple[str, str, float]  # (a, b, outcome for a: 1 win, 0 loss, 0.5 tie)
Pairs = dict[tuple[str, str], list[float]]  # (a, b) with a < b -> [comparisons, wins of a]; both may be weighted


def tally(votes: Iterable[Vote], weight: float = 1.0) -> Pairs:
    out: Pairs = {}
    for a, b, s in votes:
        if a > b:
            a, b, s = b, a, 1 - s
        cell = out.setdefault((a, b), [0.0, 0.0])
        cell[0] += weight
        cell[1] += weight * s
    return out


def merge(parts: Iterable[Pairs]) -> Pairs:
    out: Pairs = {}
    for p in parts:
        for k, (n, w) in p.items():
            cell = out.setdefault(k, [0.0, 0.0])
            cell[0] += n
            cell[1] += w
    return out


def fit_pairs(pairs: Pairs, iters: int = 500, prior: float = 1.0) -> dict[str, float]:
    """Strengths on an Elo-like scale (400*log10, mean 1000): a model rated 400 higher is expected to win 10 of 11.
    A weak prior (one win and one loss against a reference of average strength) keeps unbeaten and winless models finite."""
    wins: dict[str, float] = {}
    rivals: dict[str, list[tuple[str, float]]] = {}
    for (a, b), (n, w) in pairs.items():
        wins[a], wins[b] = wins.get(a, 0.0) + w, wins.get(b, 0.0) + n - w
        rivals.setdefault(a, []).append((b, n))
        rivals.setdefault(b, []).append((a, n))
    if not wins:
        return {}
    p = dict.fromkeys(sorted(wins), 1.0)
    for _ in range(iters):
        moved = 0.0
        for i in p:  # each update uses the newest values, which converges faster than updating all at once
            new = (wins[i] + prior) / (2 * prior / (p[i] + 1.0) + sum(n / (p[i] + p[j]) for j, n in rivals[i]))
            moved = max(moved, abs(math.log(new / p[i])))
            p[i] = new
        if moved < 1e-7:
            break
    mean = sum(math.log10(v) for v in p.values()) / len(p)
    return {k: 1000 + 400 * (math.log10(v) - mean) for k, v in p.items()}


def fit(votes: Sequence[Vote], iters: int = 500, prior: float = 1.0) -> dict[str, float]:
    return fit_pairs(tally(votes), iters, prior)


def bootstrap(by_judge: Sequence[Pairs], n: int = 300, seed: int = 3) -> dict[str, tuple[float, float]]:
    """95% intervals from resampling whole judges. One person's votes hang together, so resampling single votes would
    make the ranking look surer than it is."""
    if not by_judge:
        return {}
    rng = random.Random(seed)
    samples: dict[str, list[float]] = {}
    for _ in range(n):
        for k, v in fit_pairs(merge(rng.choices(by_judge, k=len(by_judge))), iters=100).items():
            samples.setdefault(k, []).append(v)
    out = {}
    for k, vals in samples.items():
        vals.sort()
        out[k] = (vals[int(0.025 * len(vals))], vals[min(len(vals) - 1, int(0.975 * len(vals)))])
    return out


def main_component(pairs: Pairs) -> set[str]:
    """The largest set of models linked by comparisons. Models outside it cannot be placed on the same scale."""
    near: dict[str, set[str]] = {}
    for a, b in pairs:
        near.setdefault(a, set()).add(b)
        near.setdefault(b, set()).add(a)
    best: set[str] = set()
    left = set(near)
    while left:
        seen, todo = set(), [min(left)]
        while todo:
            x = todo.pop()
            if x not in seen:
                seen.add(x)
                todo.extend(near[x] - seen)
        left -= seen
        if len(seen) > len(best):
            best = seen
    return best


def rank_range(i: str, ci: dict[str, tuple[float, float]]) -> tuple[int, int]:
    """(best, worst) place that the uncertainty leaves open for `i` among the models in `ci`."""
    lo, hi = ci[i]
    better = sum(1 for k, (other_lo, _) in ci.items() if k != i and other_lo > hi)
    worse = sum(1 for k, (_, other_hi) in ci.items() if k != i and other_hi < lo)
    return 1 + better, len(ci) - worse
