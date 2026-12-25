"""The analysis result as a short plain-language report (Markdown), and the comments with names taken out."""
from __future__ import annotations

import re
from typing import Any

from . import rule
from .profiles import clean

SHORT = {"current": "current", "words": "words", "coauthor": "co-author", "random": "random"}


def _pct(x: float | None) -> str:
    return "-" if x is None else f"{x * 100:.0f}%"


def _points(x: float) -> str:
    return f"{x * 100:+.0f}"


def verdict_line(c: dict[str, Any]) -> str:
    a, b = rule.ARM_NAMES[c["a"]], rule.ARM_NAMES[c["b"]]
    head = f"{a} against {b}:"
    if c["verdict"] == "no_decision":
        return f"{head} NO DECISION ({c['reason']})."
    if c["verdict"] == "no_clear_difference":
        return (f"{head} NO CLEAR DIFFERENCE ({_points(c['difference'])} points). This does not show they are equal: "
                f"a difference below about {c['smallest_detectable'] * 100:.0f} points could easily be missed.")
    winner, loser = (a, b) if c["verdict"] == c["a"] else (b, a)
    return f"{head} {winner.upper()} IS BETTER than {loser.lower()} by {abs(c['difference']) * 100:.0f} points."


def _table(comparisons: list[dict[str, Any]]) -> list[str]:
    rows = ["| comparison | raters | difference (points) | 97.5% interval | p | raters for / equal / against |",
            "|---|---|---|---|---|---|"]
    for c in comparisons:
        name = f"{SHORT[c['a']]} - {SHORT[c['b']]}"
        if "difference" not in c:
            rows.append(f"| {name} | {c['raters']} | - | - | - | - |")
            continue
        rows.append(f"| {name} | {c['raters']} | {_points(c['difference'])} | {_points(c['lo'])} to "
                    f"{_points(c['hi'])} | {c['p']:.3f} | {c['wins']} / {c['ties']} / {c['losses']} |")
    return rows


BAR_LINES = {
    "no_decision": "NO DECISION on the bar (too few raters or unsteady answers).",
    "clearly_reached": "Current defaults REACH the bar, and the whole interval is above it.",
    "reached": "Current defaults reach the bar on average, but the interval goes below it.",
    "not_reached": "Current defaults DO NOT reach the bar.",
}


def markdown(r: dict[str, Any], overlap: dict[str, float] | None = None) -> str:
    out = ["# Blind rating test: results", ""]
    if r["synthetic"]:
        out += ["**SYNTHETIC DATA. These numbers say nothing about real matching quality.**", ""]
    if r["rule_changed"]:
        out += ["**WARNING: the decision rule or its description changed after the pages were built.**", ""]
    out += [f"Results from {r['returned']} of {r['pages']} raters." + (
        f" Not returned: {', '.join(r['missing'])}." if r["missing"] else "")
        + (f" Unfinished: {', '.join(r['unfinished'])}." if r["unfinished"] else "")]
    out += [f"- {w}" for w in r["warnings"]]
    out += ["", "## Verdicts (rule fixed in advance)", ""]
    out += [f"- {verdict_line(c)}" for c in r["primary"]]
    out += [f"- Bar ({_pct(rule.BAR)} of suggestions worth a conversation): {BAR_LINES[r['bar']]}", ""]
    if r["returned"] < 25:
        note = (f"**Small sample.** {r['returned']} raters can only show large differences, and they are volunteers "
                "from a few fields. Treat the percentages as rough.")
        out += [note, ""]
    out += ["## Share of suggestions worth a conversation", "",
            "| way of choosing | raters | share | 95% interval | average rating (1-5) | already known |",
            "|---|---|---|---|---|---|"]
    for arm, a in r["arms"].items():
        span = f"{_pct(a['interval'][0])} to {_pct(a['interval'][1])}" if a["interval"] else "-"
        mean = f"{a['mean_rating']:.2f}" if a["mean_rating"] else "-"
        out.append(f"| {rule.ARM_NAMES[arm]} | {a['raters']} | {_pct(a['useful'])} | {span} | {mean} | "
                   f"{_pct(a['known_share'])} |")
    out += ["", "## Main comparisons (decide)", "", *_table(r["primary"])]
    out += ["", "## Other comparisons (for interest only, never decide)", "", *_table(r.get("secondary", []))]
    for mode, title in (("known_counts_against", "Known people counted as not useful"),
                        ("with_known", "Known people rated like anyone else")):
        if mode in r.get("sensitivity", {}):
            out += ["", f"## Check: {title.lower()}", "", *_table(r["sensitivity"][mode])]
    c = r["consistency"]
    out += ["", "## How steady were the answers?", ""]
    if c["pairs"]:
        kappa = "-" if c["weighted_kappa"] is None else f"{c['weighted_kappa']:.2f}"
        steady = (f"{c['pairs']} people were shown twice. Same answer: {_pct(c['exact'])}. Within one step: "
                  f"{_pct(c['within_one'])}. Same side (useful or not): {_pct(c['same_side'])}. "
                  f"Weighted kappa: {kappa}.")
        out += [steady]
    else:
        out += ["No repeated answers."]
    note = ("Raters judge different lists, so agreement between raters on single people is not measured; the "
            "\"for / equal / against\" column shows how many raters point the same way.")
    out += [note]
    if overlap:
        out += ["", "## How much the lists shared", "",
                "Share of the first list that was also in the second. High values make a difference hard to see.", "",
                *[f"- {SHORT[k.split('/')[0]]} in {SHORT[k.split('/')[1]]}: {_pct(v)}" for k, v in overlap.items()]]
    out += ["", f"{r['comments']} written reasons. Delete all rating data by {r['delete_by']}.", ""]
    return "\n".join(out)


def redact(text: str, names: list[str]) -> str:
    """Take out e-mail addresses and every name, or part of a name, of anyone in the kit. Not fool-proof."""
    parts = {p for n in names for p in [n, *re.split(r"[\s,.\-]+", n)] if len(p) >= 2}
    out = clean(text)
    for p in sorted(parts, key=len, reverse=True):
        out = re.sub(rf"(?<!\w){re.escape(p)}(?!\w)", "[name]", out, flags=re.IGNORECASE)
    return out


def comments(key: dict[str, Any], results: dict[str, dict[str, Any]]) -> str:
    """Reasons with their rating, shuffled away from raters and people by sorting on the text."""
    lines = []
    for raw in results.values():
        for r in raw["ratings"]:
            if str(r.get("reason") or "").strip():
                text = " ".join(redact(str(r["reason"]), list(key["names"].values())).split())
                lines.append(f"[{r.get('rating') if r.get('rating') else '-'}] {text}")
    head = "Read before sharing: names are removed by a simple search, which can miss nicknames and descriptions.\n\n"
    return head + "\n".join(sorted(lines)) + "\n"
