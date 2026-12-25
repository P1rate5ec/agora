"""Made-up raters with known preferences, to check that the analysis finds what is there and nothing else.
Refuses kits built from real profiles: results must only ever come from real people there."""
from __future__ import annotations

import random
from typing import Any

SCENARIOS = ("planted", "null", "noise")
# planted: the chance a person is worth a conversation, by the best list they are in.
PLANTED = {"current": 0.75, "coauthor": 0.55, "words": 0.45, "random": 0.20}


class SimulationError(ValueError):
    pass


def chance(arms: list[str], planted: dict[str, float] | None = None) -> float:
    return max((planted or PLANTED)[a] for a in arms)


def true_shares(key: dict[str, Any], planted: dict[str, float] | None = None) -> dict[str, float]:
    """What an endless number of such raters would give for each arm's list."""
    out = {}
    for arm in PLANTED:
        per_rater = []
        for r in key["raters"].values():
            arms_of = {i["candidate"]: i["arms"] for i in r["items"]}
            ps = [chance(arms_of[p], planted) for p in r["arm_lists"][arm]]
            if ps:
                per_rater.append(sum(ps) / len(ps))
        out[arm] = sum(per_rater) / len(per_rater) if per_rater else 0.0
    return out


def simulate(key: dict[str, Any], scenario: str, seed: int = 0, known_rate: float = 0.08,
             steady: float = 0.85) -> dict[str, dict[str, Any]]:
    """Rater code -> a results file as the page would save it."""
    if not key.get("synthetic"):
        raise SimulationError("this kit holds real profiles; simulated answers are only for synthetic kits")
    if scenario not in SCENARIOS:
        raise SimulationError(f"unknown scenario {scenario}")
    out: dict[str, dict[str, Any]] = {}
    for code, r in key["raters"].items():
        rng = random.Random(f"{seed}:{code}")
        generosity = rng.uniform(0.2, 0.7)
        firsts: dict[str, tuple[int, bool]] = {}
        ratings = []
        for n, item in enumerate(r["items"], 1):
            person = item["candidate"]
            if person not in firsts:
                p = chance(item["arms"]) if scenario == "planted" else generosity
                value = rng.choice((4, 5) if rng.random() < p else (1, 2, 3))
                firsts[person] = (value, rng.random() < known_rate)
                rating = value
            else:
                rating = firsts[person][0]
                if rng.random() > steady:
                    rating = min(5, max(1, rating + rng.choice((-1, 1))))
            if scenario == "noise":
                rating = rng.randint(1, 5)
            ratings.append({"item_id": item["item_id"], "position": n, "rating": rating,
                            "known": firsts[person][1], "reason": ""})
        out[code] = {"schema": 1, "kit_id": key["kit_id"], "rater": code, "exported_on": "2000-01-01",
                     "consent": {"agreed": True, "on": "2000-01-01", "version": key["consent_version"]},
                     "complete": True, "ratings": ratings}
    return out
