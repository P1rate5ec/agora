"""Turn the returned results files into the report, following the pre-registered rule (rule.py). No names and no
person ids appear in anything written here."""
from __future__ import annotations

import json
import statistics
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import rule, stats
from .build import KEY_NAME

RATINGS = (None, 0, 1, 2, 3, 4, 5)


class ResultsError(ValueError):
    pass


@dataclass
class Judged:
    """One rater's answers: per person, the first answer and whether they are already known."""

    rating: dict[str, int] = field(default_factory=dict)  # person -> 1..5 (first showing; else second)
    known: set[str] = field(default_factory=set)
    repeats: list[tuple[int, int]] = field(default_factory=list)
    answered: int = 0
    total: int = 0


def load_key(kit: Path) -> dict[str, Any]:
    return json.loads((kit / KEY_NAME).read_text(encoding="utf-8"))


def check_result(key: dict[str, Any], raw: Any) -> str:
    """The rater code, or ResultsError saying what is wrong with the file."""
    if not isinstance(raw, dict) or raw.get("schema") != 1:
        raise ResultsError("not a results file")
    if raw.get("kit_id") != key["kit_id"]:
        raise ResultsError("belongs to another kit")
    code = raw.get("rater")
    if code not in key["raters"]:
        raise ResultsError("unknown rater code")
    consent = raw.get("consent")
    if not isinstance(consent, dict) or consent.get("agreed") is not True or not consent.get("on"):
        raise ResultsError("no consent recorded")
    ids = {i["item_id"] for i in key["raters"][code]["items"]}
    seen: set[str] = set()
    for r in raw.get("ratings") or []:
        rating = r.get("rating") if isinstance(r, dict) else None
        if not isinstance(r, dict) or r.get("item_id") not in ids or r["item_id"] in seen:
            raise ResultsError("items do not match the page")
        if isinstance(rating, bool) or rating not in RATINGS:
            raise ResultsError("a rating is out of range")
        seen.add(r["item_id"])
    return code


def read_results(key: dict[str, Any], folder: Path) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Rater code -> results, and warnings. Of two files from one rater the fuller (then later) one is used."""
    best: dict[str, tuple[tuple[int, str], dict[str, Any]]] = {}
    warnings: list[str] = []
    for path in sorted(folder.glob("*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            code = check_result(key, raw)
        except (ValueError, UnicodeDecodeError) as exc:
            warnings.append(f"{path.name}: not used ({exc if isinstance(exc, ResultsError) else 'not readable'})")
            continue
        rank = (sum(1 for r in raw["ratings"] if r.get("rating") is not None), str(raw.get("exported_on") or ""))
        if code in best:
            warnings.append(f"{code}: more than one file, the fuller one is used")
        if code not in best or rank > best[code][0]:
            best[code] = (rank, raw)
    return {c: v[1] for c, v in best.items()}, warnings


def judged(items: list[dict[str, Any]], raw: dict[str, Any]) -> Judged:
    given = {r["item_id"]: r for r in raw["ratings"]}
    out = Judged(total=len(items))
    first: dict[str, int] = {}
    ordered = sorted(items, key=lambda i: i["repeat_of"] is not None)  # originals before second showings
    for item in ordered:
        r = given.get(item["item_id"]) or {}
        person, rating = item["candidate"], r.get("rating")
        if rating is not None:
            out.answered += 1
        if r.get("known") is True:
            out.known.add(person)
        if not rating:
            continue
        out.rating.setdefault(person, rating)
        if item["repeat_of"] is None:
            first[item["item_id"]] = rating
        elif item["repeat_of"] in first:
            out.repeats.append((first[item["repeat_of"]], rating))
    return out


def arm_value(j: Judged, people: list[str], mode: str) -> float | None:
    """One rater's value for one arm's list, or None when too few people in it were judged.

    mode: "useful" (known people left out), "known_counts_against", "with_known", "mean_rating".
    """
    values: list[float] = []
    for p in people:
        known, rating = p in j.known, j.rating.get(p)
        if mode == "known_counts_against" and known:
            values.append(0.0)
        elif rating is None or (known and mode in ("useful", "mean_rating")):
            continue
        else:
            values.append(float(rating) if mode == "mean_rating" else float(rating >= rule.USEFUL_FROM))
    return statistics.fmean(values) if len(values) >= rule.MIN_ITEMS else None


def per_arm(key: dict[str, Any], by_rater: dict[str, Judged], mode: str) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {a: {} for a in rule.ARMS}
    for code, j in by_rater.items():
        for arm in rule.ARMS:
            v = arm_value(j, key["raters"][code]["arm_lists"][arm], mode)
            if v is not None:
                out[arm][code] = v
    return out


def compare(values: dict[str, dict[str, float]], a: str, b: str, quality_problem: str) -> dict[str, Any]:
    codes = sorted(set(values[a]) & set(values[b]))
    diffs = [values[a][c] - values[b][c] for c in codes]
    out: dict[str, Any] = {"a": a, "b": b, "raters": len(codes)}
    if len(codes) >= 2:
        mean = statistics.fmean(diffs)
        lo, hi = stats.interval(diffs, rule.ALPHA)
        out.update(difference=mean, lo=lo, hi=hi, p=stats.sign_flip_p(diffs),
                   smallest_detectable=stats.smallest_detectable(diffs),
                   wins=sum(d > 1e-9 for d in diffs), ties=sum(abs(d) <= 1e-9 for d in diffs),
                   losses=sum(d < -1e-9 for d in diffs))
    if len(codes) < rule.MIN_RATERS:
        out.update(verdict="no_decision", reason=f"only {len(codes)} raters, at least {rule.MIN_RATERS} needed")
    elif quality_problem:
        out.update(verdict="no_decision", reason=quality_problem)
    elif (abs(out["difference"]) >= rule.MIN_DIFFERENCE - 1e-9 and out["p"] < rule.ALPHA
          and (out["lo"] > 0 or out["hi"] < 0)):
        out.update(verdict=a if out["difference"] > 0 else b, reason="")
    else:
        out.update(verdict="no_clear_difference", reason="")
    return out


def quality(consistency: dict[str, Any]) -> str:
    """Empty when the answers are steady enough to decide on."""
    if consistency["pairs"] < rule.MIN_REPEAT_PAIRS:
        return (f"only {consistency['pairs']} repeated answers, at least {rule.MIN_REPEAT_PAIRS} needed "
                "to tell whether answers are steady")
    if consistency["same_side"] < rule.MIN_SAME_SIDE:
        return (f"answers were not steady: only {consistency['same_side']:.0%} of repeated people got the same "
                "side both times")
    return ""


def analyze(key: dict[str, Any], results: dict[str, dict[str, Any]], warnings: list[str] | None = None,
            secondary: bool = True) -> dict[str, Any]:
    by_rater = {c: judged(key["raters"][c]["items"], raw) for c, raw in results.items()}
    cons = stats.consistency([p for j in by_rater.values() for p in j.repeats])
    problem = quality(cons)
    useful = per_arm(key, by_rater, "useful")
    ratings = per_arm(key, by_rater, "mean_rating") if secondary else {a: {} for a in rule.ARMS}
    arms: dict[str, Any] = {}
    for arm in rule.ARMS:
        vals = list(useful[arm].values())
        listed = [(p, by_rater[c]) for c in by_rater for p in key["raters"][c]["arm_lists"][arm]
                  if p in by_rater[c].rating or p in by_rater[c].known]
        arms[arm] = {"raters": len(vals), "useful": statistics.fmean(vals) if vals else None,
                     "interval": stats.interval(vals, 0.05) if len(vals) >= 2 else None,
                     "mean_rating": statistics.fmean(ratings[arm].values()) if ratings[arm] else None,
                     "known_share": sum(p in j.known for p, j in listed) / len(listed) if listed else None}
    cur = arms["current"]
    if cur["raters"] < rule.MIN_RATERS or problem:
        bar = "no_decision"
    elif cur["useful"] >= rule.BAR - 1e-9:
        bar = "clearly_reached" if cur["interval"][0] >= rule.BAR else "reached"
    else:
        bar = "not_reached"
    out: dict[str, Any] = {
        "kit_id": key["kit_id"], "synthetic": key["synthetic"], "delete_by": key["delete_by"],
        "rule_changed": key["rule_fingerprint"] != rule.fingerprint(), "rule_version": rule.RULE_VERSION,
        "pages": len(key["raters"]), "returned": len(results),
        "missing": sorted(set(key["raters"]) - set(results)),
        "unfinished": sorted(c for c, j in by_rater.items() if j.answered < j.total),
        "consistency": cons, "quality_problem": problem, "arms": arms, "bar": bar,
        "primary": [compare(useful, a, b, problem) for a, b in rule.PRIMARY],
        "comments": sum(1 for raw in results.values() for r in raw["ratings"] if str(r.get("reason") or "").strip()),
        "warnings": list(warnings or []),
    }
    if secondary:
        out["secondary"] = [compare(useful, a, b, problem) for a, b in rule.SECONDARY]
        out["sensitivity"] = {
            mode: [compare(per_arm(key, by_rater, mode), a, b, problem) for a, b in rule.PRIMARY]
            for mode in ("known_counts_against", "with_known")}
    return out
