"""Measures the matcher on labelled pairs: `python -m agora.modules.anomaly.evaluate pairs.json [--split dev] [--model]`.

`--model` also embeds the texts with the configured AGORA_EMBEDDING_MODEL and prints precision and recall per cosine
threshold, which is how a number gets into compare.MEANING_MIN. Offline apart from that model's own files."""
from __future__ import annotations

import argparse
import itertools
import json
from collections import Counter
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from . import compare as cp
from . import signature as sg

SAME = frozenset("apq")
Pair = tuple[str, str, bool, dict[str, Any], dict[str, Any]]  # (scenario, kind, should match, one, other)


def pairs(data: dict[str, Any], split: str) -> Iterator[Pair]:
    """Within a scenario every pair with at least one of a, p, q; plus each scenario's first entry against the others'."""
    chosen = [s for s in data["scenarios"] if s["split"] == split]
    for s in chosen:
        e = s["entries"]
        for x, y in itertools.combinations(e, 2):
            if x in SAME and y in SAME:
                yield s["id"], "same", True, e[x], e[y]
            elif x in SAME or y in SAME:
                yield s["id"], y if x in SAME else x, False, e[x], e[y]
    for s, t in itertools.combinations(chosen, 2):
        yield f"{s['id']}/{t['id']}", "unrelated", False, s["entries"]["a"], t["entries"]["a"]


def score(data: dict[str, Any], split: str, decide: Callable[[dict[str, Any], dict[str, Any]], bool]) -> dict[str, Any]:
    n: Counter[str] = Counter()
    wrong: list[str] = []
    for name, kind, want, a, b in pairs(data, split):
        got = decide(a, b)
        n[("t" if got == want else "f") + ("p" if got else "n")] += 1
        n["near"] += not want and kind != "unrelated"
        if got != want:
            wrong.append(f"{name}: {'missed' if want else 'wrongly matched ' + kind}")
    tp, fp, fn = n["tp"], n["fp"], n["fn"]
    return {"split": split, "pairs": sum(n[k] for k in ("tp", "fp", "fn", "tn")), "should_match": tp + fn, "near_misses": n["near"],
            "true_matches": tp, "false_matches": fp, "missed": fn,
            "precision": round(tp / (tp + fp), 3) if tp + fp else None, "recall": round(tp / (tp + fn), 3) if tp + fn else None,
            "wrong": wrong}


def by_words(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return cp.compare(sg.build(a), sg.build(b)).match


def main() -> None:  # pragma: no cover - a command line around the functions above
    from agora.core.db import cosine
    from agora.core.embeddings import get_embedder

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("file", type=Path)
    ap.add_argument("--split", choices=("dev", "holdout"), default="dev")
    ap.add_argument("--model", action="store_true")
    args = ap.parse_args()
    data = json.loads(args.file.read_text(encoding="utf-8"))
    print(json.dumps({"words": score(data, args.split, by_words)}, indent=1))
    if not args.model:
        return
    emb = get_embedder()
    print("model:", cp.model_id(emb) or "none configured (word hashing)")
    vec = {id(e): emb.embed([sg.story_text(e)])[0] for s in data["scenarios"] if s["split"] == args.split for e in s["entries"].values()}
    for t in (x / 100 for x in range(50, 100, 2)):
        res = score(data, args.split, lambda a, b, t=t: cp.compare(sg.build(a), sg.build(b), cosine(vec[id(a)], vec[id(b)]), t).match)
        print(t, res["precision"], res["recall"], res["wrong"][:4])


if __name__ == "__main__":  # pragma: no cover
    main()
