"""Write the JSON result and the short markdown report."""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from .evaluate import METRICS

SYNTHETIC_BANNER = ("> **SYNTHETIC DATA. These numbers check that the harness runs. They are NOT evidence of match "
                    "quality and must never be quoted as such.**")
NO_MODEL = ("> **The real embedding model did not run**, so this report says nothing about the model used on the "
            "test server. Systems marked unavailable list why.")


def _f(x: Any) -> str:
    return "n/a" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.3f}"


def _ci(s: dict[str, Any] | None) -> str:
    if not s:
        return "n/a"
    return f"{_f(s.get('mean'))} [{_f(s.get('lo'))}, {_f(s.get('hi'))}]"


def _dist(d: dict[str, Any]) -> str:
    return ", ".join(f"{k} {v:g}" if isinstance(v, int | float) else f"{k} {v}" for k, v in d.items())


def write_json(result: dict[str, Any], path: str | Path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(result, indent=2, sort_keys=True, default=str), encoding="utf-8")


def _metric_table(rows: list[tuple[str, dict[str, Any]]]) -> list[str]:
    out = ["| system | " + " | ".join(METRICS) + " |", "|---|" + "---|" * len(METRICS)]
    for name, metrics in rows:
        out.append(f"| {name} | " + " | ".join(_ci(metrics.get(m)) for m in METRICS) + " |")
    return out


def render_markdown(r: dict[str, Any]) -> str:
    ds, sp, pool = r["dataset"], r["split"], r["pool"]
    systems: dict[str, dict[str, Any]] = r["systems"]
    lines = ["# Matching evaluation: held-out first-time co-authors", ""]
    if ds.get("synthetic"):
        lines += [SYNTHETIC_BANNER, ""]
    model_ran = any(s["kind"] == "production" and s["available"] and s.get("model") != "hashing-stand-in"
                    for s in systems.values())
    if not model_ran:
        lines += [NO_MODEL, ""]
    lines += [
        f"- Generated: {r['generated_at']}",
        (f"- Dataset: {ds.get('slice') or ds.get('source') or 'unknown'} (source: {ds.get('source', 'unknown')}, "
        f"built {ds.get('built_at', 'n/a')})"),
        (f"- Split: fingerprints from works before {sp['cutoff_year']}; positives = first co-authorship in "
        f"{sp['cutoff_year']}-{sp['cutoff_year'] + sp['horizon_years'] - 1} on works with at most "
        f"{sp['max_team_for_positives']} authors; prior co-authors excluded (treated as existing connections)."),
        (f"- Authors: {sp['n_authors']}; candidates with a fingerprint: {sp['n_candidates']}; queries scored: "
        f"{sp['n_queries_scored']} (of {sp['n_queries']}); positive pairs: {sp['n_positive_pairs']}."),
        f"- **Candidate pool per query**: {_dist(pool['candidates_per_query'])}. Random recall@10 is about 10 / pool.",
        (f"- Positives per query: {_dist(pool['positives_per_query'])}; unreachable positives (no pre-cut-off work): "
        f"{sp['n_unreachable_positives']}; future co-author keys outside the pool: "
        f"{sp['n_out_of_pool_future_coauthor_keys']}."),
        f"- Intervals: {r['bootstrap']['interval']}, {r['bootstrap']['reps']} resamples, seed {r['bootstrap']['seed']}.",
        "",
        "## Systems", "",
        "| system | kind | model | dim | status |", "|---|---|---|---|---|",
    ]
    for name, s in systems.items():
        status = "ran" if s["available"] else f"NOT RUN: {s.get('unavailable_reason', '')}"
        lines.append(f"| {name} | {s['kind']} | {s.get('model') or '-'} | {s.get('dim') or '-'} | {status} |")
    if r.get("note"):
        lines += ["", f"**{r['note']}**"]
    ran = [(n, s["metrics"]) for n, s in systems.items() if s.get("metrics")]
    if ran:
        lines += ["", "## Metrics (mean [95% CI])", "",
                  ("Production rows: recall@10 and nDCG@10 come from `suggestions(limit=10)`, recall@20 from "
                  "`limit=20`, MRR from the full re-ranked list."), ""]
        lines += _metric_table(ran)
    if r["deltas"]:
        lines += ["", "## Paired differences (same queries)", "", *_metric_table(sorted(r["deltas"].items()))]
    for name, s in systems.items():
        if not s.get("per_field"):
            continue
        lines += ["", f"### {name}: per field (field of the query's primary topics)", "",
                  "| field | n | recall@10 | mrr |", "|---|---|---|---|"]
        for f, m in s["per_field"].items():
            lines.append(f"| {f} | {m['recall@10']['n']} | {_ci(m['recall@10'])} | {_ci(m['mrr'])} |")
        kinds = s.get("by_positive_kind") or {}
        lines.append("")
        lines.append("Recall@10 by positive kind: " + "; ".join(
            f"{k.replace('_', ' ')}: {_ci(v.get('recall@10'))} (n={(v.get('recall@10') or {}).get('n', 0)})"
            for k, v in kinds.items()))
        if s.get("diagnostics"):
            d = s["diagnostics"]
            lines.append(f"Diagnostics: top-10 equal to full re-rank top-10 in "
                         f"{_f(d['share_top10_equal_to_full_rerank_top10'])} of queries; list-length mismatches: "
                         f"{d['queries_where_full_list_length_differs_from_candidate_count']}.")
    if r["prior_check"]:
        lines += ["", "## Known collaborators (cold network: nobody connected yet)", ""]
        for name, pc in r["prior_check"].items():
            lines.append(f"- {name}: prior co-authors recall@10 {_ci(pc['prior_coauthors'].get('recall@10'))} "
                         f"(n={pc['n_queries_prior']}); new co-authors when competing with them: recall@10 "
                         f"{_ci(pc['new_coauthors_cold_network'].get('recall@10'))}, MRR "
                         f"{_ci(pc['new_coauthors_cold_network'].get('mrr'))} (n={pc['n_queries_new']}).")
    lines += ["", "## Limits", "", *[f"- {x}" for x in r["limits"]], ""]
    return "\n".join(lines)


def write_markdown(result: dict[str, Any], path: str | Path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(render_markdown(result), encoding="utf-8")
