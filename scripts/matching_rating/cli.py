"""Commands: sample, build, simulate, analyze."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path


def _say(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="kit.py", description="Blind rating test of matching suggestions")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("sample", help="write an invented profiles file, for a trial run")
    s.add_argument("--out", type=Path, required=True)
    s.add_argument("--seed", type=int, default=3)
    b = sub.add_parser("build", help="make one rating page per rater")
    b.add_argument("--profiles", type=Path, required=True)
    b.add_argument("--out", type=Path, required=True, help="new folder; outside the repository for real people")
    b.add_argument("--delete-by", type=date.fromisoformat, required=True, help="YYYY-MM-DD, shown to raters")
    b.add_argument("--contact", required=True, help="whom raters ask, shown on the page")
    b.add_argument("--per-arm", type=int, default=6)
    b.add_argument("--repeats", type=int, default=4)
    b.add_argument("--seed", type=int, default=None)
    m = sub.add_parser("simulate", help="made-up answers, synthetic kits only")
    m.add_argument("--kit", type=Path, required=True)
    m.add_argument("--scenario", choices=("planted", "null", "noise"), default="planted")
    m.add_argument("--seed", type=int, default=0)
    a = sub.add_parser("analyze", help="read the returned files and write the report")
    a.add_argument("--kit", type=Path, required=True)
    a.add_argument("--results", type=Path, default=None, help="default: <kit>/results")
    a.add_argument("--comments", action="store_true", help="also write the written reasons, names removed")
    return p


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return _run(args)
    except (ValueError, OSError) as exc:
        _say(f"error: {exc}")
        return 2


def _run(args: argparse.Namespace) -> int:
    if args.command == "sample":
        from .sample import build

        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(build(args.seed), indent=1), encoding="utf-8")
        _say(f"wrote {args.out} (invented people)")
    elif args.command == "build":
        from . import profiles
        from .build import build

        summary = build(profiles.load(args.profiles), args.out, args.delete_by, args.contact, args.per_arm,
                        args.repeats, args.seed)
        _say(f"{summary['pages']} pages in {args.out / 'pages'}, {summary['items_per_page'][0]} to "
             f"{summary['items_per_page'][1]} people each")
        _say("shared between lists: " + ", ".join(f"{k} {v:.0%}" for k, v in summary["overlap_between_arms"].items()))
        for w in summary["warnings"]:
            _say(f"warning: {w}")
        _say("keep the PRIVATE_ files to yourself; send each rater only their own page")
    elif args.command == "simulate":
        from .analyze import load_key
        from .simulate import simulate

        out = args.kit / "results"
        if any(out.glob("*.json")):
            raise ValueError(f"{out} already holds results files")
        out.mkdir(exist_ok=True)
        for code, data in simulate(load_key(args.kit), args.scenario, args.seed).items():
            (out / f"rating-{code}.json").write_text(json.dumps(data), encoding="utf-8")
        _say(f"wrote simulated answers to {out}")
    else:
        from .analyze import analyze, load_key, read_results
        from .build import overlaps_from_key
        from .report import comments, markdown

        key = load_key(args.kit)
        results, warnings = read_results(key, args.results or args.kit / "results")
        result = analyze(key, results, warnings)
        text = markdown(result, overlaps_from_key(key))
        (args.kit / "report.md").write_text(text, encoding="utf-8")
        (args.kit / "result.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
        if args.comments:
            (args.kit / "comments.txt").write_text(comments(key, results), encoding="utf-8")
        print(text)
    return 0
