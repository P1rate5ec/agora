#!/usr/bin/env python3.11
"""The agent team's runner: budgets, gates, oracle hashes and feature acceptance.

Deterministic, standard library only, no network. Every state change the team makes goes through
this script, so counts, stops and `passes` flags are decided by code, never by a model.

Exit codes: 0 ok / continue; 1 refused (bad input, oracle changed, verdict rejected); 3 blocked
(a runner stop: budget spent or the same failure repeated). The orchestrator obeys them.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

STAGES = [
    "00_intake",
    "01_discover",
    "02_spec",
    "03_plan",
    "04_failing_proof",
    "05_build",
    "06_verify",
    "07_review",
    "08_release",
    "09_record",
]
DEFAULT_BUDGET = {
    "max_tries_per_unit": 5,
    "max_same_error": 3,
    "max_total_tries": 60,
    "max_review_rounds": 3,
    "max_dispatches_without_accept": 10,
}
EXIT_OK, EXIT_REFUSED, EXIT_BLOCKED = 0, 1, 3
UNIT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*(?:\.[A-Za-z0-9_-]+)*$")


class RefusedError(Exception):
    """A request the runner will not carry out."""


class BlockedError(Exception):
    """A runner stop: the loop must end and go to a human."""


def now_utc() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def team_dir(root: Path) -> Path:
    return root / ".agent_team"


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise RefusedError(f"missing file: {path.name}") from exc
    except ValueError as exc:
        raise RefusedError(f"invalid JSON in {path.name}: {exc}") from exc


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, path)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_state(root: Path) -> dict[str, Any]:
    state: Any = read_json(team_dir(root) / "state.json")
    if not isinstance(state, dict) or state.get("version") != 1:
        raise RefusedError("state.json must be an object with version 1")
    state.setdefault("budget", dict(DEFAULT_BUDGET))
    state.setdefault("units", {})
    state.setdefault("gates", [])
    state.setdefault("total_tries", 0)
    return state


def load_features(root: Path) -> dict[str, Any]:
    data = read_json(team_dir(root) / "features.json")
    if not isinstance(data, dict) or not isinstance(data.get("features"), list):
        raise RefusedError("features.json needs a 'features' list")
    return data


def find_feature(features: dict[str, Any], unit: str) -> dict[str, Any]:
    for feat in features["features"]:
        if feat.get("id") == unit:
            found: dict[str, Any] = feat
            return found
    raise RefusedError(f"unknown unit: {unit}")


def unit_state(state: dict[str, Any], unit: str) -> dict[str, Any]:
    entry: dict[str, Any] = state["units"].setdefault(unit, {"tries": 0, "errors": [], "status": "open"})
    return entry


def append_line(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(text.rstrip("\n") + "\n")


# --- commands ---------------------------------------------------------------------------------


def cmd_init(root: Path, args: argparse.Namespace) -> str:
    tdir = team_dir(root)
    for sub in ("handoffs", "verdicts"):
        (tdir / sub).mkdir(parents=True, exist_ok=True)
    baseline = args.baseline or git_head(root)
    state_path = tdir / "state.json"
    state: dict[str, Any] = load_state(root) if state_path.exists() else {"version": 1}
    state.setdefault("budget", dict(DEFAULT_BUDGET))
    state.setdefault("units", {})
    state.setdefault("gates", [])
    state.setdefault("total_tries", 0)
    state.setdefault("stage", STAGES[0])
    state["baseline_commit"] = baseline
    write_json(state_path, state)
    if not (tdir / "features.json").exists():
        write_json(tdir / "features.json", {"version": 1, "features": []})
    if not (tdir / "protected.json").exists():
        write_json(tdir / "protected.json", {"version": 1, "files": {}})
    return f"initialized; baseline {baseline}"


def git_head(root: Path) -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, check=True, timeout=10
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise RefusedError("cannot read the git HEAD; pass --baseline <sha>") from exc
    return out.stdout.strip()


def cmd_stage(root: Path, args: argparse.Namespace) -> str:
    if args.name not in STAGES:
        raise RefusedError(f"unknown stage {args.name}; one of {', '.join(STAGES)}")
    state = load_state(root)
    state["stage"] = args.name
    write_json(team_dir(root) / "state.json", state)
    return f"stage {args.name}"


def validate_feature_list(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, dict) or not isinstance(data.get("features"), list) or not data["features"]:
        raise RefusedError("feature file needs a non-empty 'features' list")
    seen: set[str] = set()
    for i, feat in enumerate(data["features"]):
        if not isinstance(feat, dict):
            raise RefusedError(f"features[{i}] must be an object")
        fid = feat.get("id")
        if not isinstance(fid, str) or not UNIT_ID.match(fid) or fid in seen:
            raise RefusedError(f"features[{i}] needs a unique id of letters, digits, '.', '_' or '-'")
        seen.add(fid)
        if feat.get("passes") is not False:
            raise RefusedError(f"{fid}: every feature must start with passes: false")
        if feat.get("verifier_confirmed") or feat.get("accepted"):
            raise RefusedError(f"{fid}: verifier_confirmed and accepted are set by the runner, not the plan")
        criteria = feat.get("criteria")
        if not isinstance(criteria, list) or not criteria:
            raise RefusedError(f"{fid}: needs a non-empty criteria list")
        keys: set[str] = set()
        for c in criteria:
            if not isinstance(c, dict) or not c.get("text") or not c.get("check"):
                raise RefusedError(f"{fid}: each criterion needs text and a check command")
            key = criterion_key(c)
            if key in keys:
                raise RefusedError(f"{fid}: two criteria share the key {key!r}; give them ids")
            keys.add(key)
    features: list[dict[str, Any]] = data["features"]
    return features


def cmd_load_features(root: Path, args: argparse.Namespace) -> str:
    new = validate_feature_list(read_json(Path(args.path)))
    current = load_features(root)
    if current["features"]:
        if not args.replace:
            raise RefusedError("features.json is not empty; pass --replace (refused if any feature passes)")
        if any(f.get("passes") is True for f in current["features"]):
            raise RefusedError("refusing to replace a checklist with accepted features")
    write_json(team_dir(root) / "features.json", {"version": 1, "features": new})
    return f"loaded {len(new)} features"


def match_globs(root: Path, globs: list[str]) -> list[Path]:
    found: set[Path] = set()
    for raw in globs:
        if raw.startswith("/") or ".." in Path(raw).parts:
            raise RefusedError(f"glob must be relative and inside the project: {raw}")
        # Before Python 3.13, "dir/**" matches directories only.
        pattern = raw + "/*" if raw.endswith("**") else raw
        found.update(p for p in root.glob(pattern) if p.is_file())
    return sorted(found)


def gate_after(state: dict[str, Any], name: str, after: str | None) -> bool:
    """True if a gate with this name was recorded after `after` (ISO UTC strings sort in time order)."""
    return any(g.get("name") == name and (after is None or str(g.get("at", "")) > after) for g in state["gates"])


def cmd_freeze(root: Path, args: argparse.Namespace) -> str:
    files = match_globs(root, args.glob)
    if not files:
        raise RefusedError("no files matched; nothing to freeze")
    path = team_dir(root) / "protected.json"
    data: Any = read_json(path) if path.exists() else {"version": 1, "files": {}}
    recorded: dict[str, str] = data.setdefault("files", {})
    state = load_state(root)
    recorded_list = state.get("protected_sha256")
    if not args.replace and recorded_list and path.exists() and sha256(path) != recorded_list:
        raise RefusedError("protected.json changed since the last freeze; only a gated --replace may proceed")
    if args.replace:
        if not gate_after(state, "refreeze", state.get("last_freeze_at")):
            raise RefusedError(
                "re-freezing changes the oracle; record the founder's yes first (gate refreeze --quote ...); "
                "each yes covers one re-freeze"
            )
        recorded.clear()
    added = 0
    for f in files:
        rel = f.relative_to(root).as_posix()
        if rel not in recorded:
            recorded[rel] = sha256(f)
            added += 1
    heldout_dir = team_dir(root) / "heldout"
    data["heldout"] = {f.relative_to(root).as_posix(): sha256(f) for f in sorted(heldout_dir.rglob("*")) if f.is_file()}
    write_json(path, data)
    state["last_freeze_at"] = now_utc()
    state["protected_sha256"] = sha256(path)
    write_json(team_dir(root) / "state.json", state)
    return f"frozen {added} new files; {len(recorded)} protected"


def oracle_problems(root: Path, tree: Path | None = None) -> list[str]:
    """Compare the frozen hashes (kept in root) with the files in `tree` (default root).

    Pass the implementer's worktree as `tree`: that is where a test would have been changed. Also
    re-checks protected.json against the hash recorded at freeze, and each accepted feature's verdict
    file against the hash recorded at accept. These are tripwires: an agent with a shell can rewrite
    both sides, which shows in the git diff, not here.
    """
    path = team_dir(root) / "protected.json"
    data = read_json(path)
    state = load_state(root)
    problems: list[str] = []
    recorded = state.get("protected_sha256")
    if recorded and sha256(path) != recorded:
        problems.append("changed: .agent_team/protected.json (since the last freeze)")
    base = (tree or root).resolve()
    for rel, digest in sorted(data.get("files", {}).items()):
        f = base / rel
        if not f.is_file():
            problems.append(f"missing: {rel}")
        elif sha256(f) != digest:
            problems.append(f"changed: {rel}")
    for rel, digest in sorted(data.get("heldout", {}).items()):
        f = root / rel
        if not f.is_file() or sha256(f) != digest:
            problems.append(f"held-out check changed or missing: {rel}")
    for feat in load_features(root)["features"]:
        acc = feat.get("accepted")
        if feat.get("passes") is True:
            vfile = verdict_path(root, str(feat.get("id")))
            if not isinstance(acc, dict) or not vfile.is_file() or sha256(vfile) != acc.get("verdict_sha256"):
                problems.append(f"passes without a matching verdict: {feat.get('id')}")
    return problems


def tree_arg(args: argparse.Namespace) -> Path | None:
    return Path(args.tree) if getattr(args, "tree", None) else None


def verdict_path(root: Path, unit: str) -> Path:
    return team_dir(root) / "verdicts" / f"{unit}.json"


def cmd_check_oracle(root: Path, args: argparse.Namespace) -> str:
    problems = oracle_problems(root, tree_arg(args))
    if problems:
        raise RefusedError("oracle changed; stop the loop and ask the founder:\n" + "\n".join(problems))
    return "oracle intact"


def cmd_iter(root: Path, args: argparse.Namespace) -> str:
    state = load_state(root)
    find_feature(load_features(root), args.unit)
    budget = state["budget"]
    no_progress = int(budget.get("max_dispatches_without_accept", 10))
    u = unit_state(state, args.unit)
    if u["status"] != "open":
        raise BlockedError(f"{args.unit} is {u['status']}")
    if state["total_tries"] >= budget["max_total_tries"]:
        raise BlockedError(f"run budget spent: {state['total_tries']} tries")
    if u["tries"] >= budget["max_tries_per_unit"]:
        u["status"] = "blocked"
        write_json(team_dir(root) / "state.json", state)
        raise BlockedError(f"{u['tries']} tries spent on {args.unit}")
    if int(state.get("since_accept", 0)) >= no_progress:
        raise BlockedError(f"no progress: {no_progress} tries since the last accepted feature")
    u["tries"] += 1
    state["total_tries"] += 1
    state["since_accept"] = int(state.get("since_accept", 0)) + 1
    message = "VERIFY: oracle green, dispatch the verifier"
    if args.result == "fail":
        first = (args.first_error or "").strip()
        if not first:
            raise RefusedError("a failed try needs --first-error with the first failing line")
        u["errors"] = (u["errors"] + [first])[-budget["max_same_error"] :]
        if len(u["errors"]) == budget["max_same_error"] and len(set(u["errors"])) == 1:
            u["status"] = "blocked"
            message = f"same failure {budget['max_same_error']} times in a row"
        elif u["tries"] >= budget["max_tries_per_unit"]:
            u["status"] = "blocked"
            message = f"{u['tries']} tries spent on {args.unit}"
        else:
            message = f"CONTINUE: try {u['tries']} of {budget['max_tries_per_unit']}"
    else:
        u["errors"] = []
    write_json(team_dir(root) / "state.json", state)
    if u["status"] == "blocked":
        raise BlockedError(message)
    return message


def cmd_review(root: Path, args: argparse.Namespace) -> str:
    """Count review rounds for a feature id, or a free-form round id such as SPEC or RELEASE."""
    state = load_state(root)
    rounds: dict[str, int] = state.setdefault("review_rounds", {})
    rounds[args.round_id] = rounds.get(args.round_id, 0) + 1
    write_json(team_dir(root) / "state.json", state)
    cap = state["budget"]["max_review_rounds"]
    if rounds[args.round_id] > cap:
        raise BlockedError(f"review round cap {cap} reached on {args.round_id}; take the open findings to the founder")
    return f"review round {rounds[args.round_id]} of {cap}"


def cmd_gate(root: Path, args: argparse.Namespace) -> str:
    quote = args.quote.strip()
    if not quote:
        raise RefusedError("a gate needs the founder's own words in --quote")
    state = load_state(root)
    state["gates"].append({"name": args.name, "quote": quote, "at": now_utc()})
    write_json(team_dir(root) / "state.json", state)
    return f"gate {args.name} recorded"


def cmd_confirm(root: Path, args: argparse.Namespace) -> str:
    """Record that the verifier confirmed a feature's criteria are checkable (before any build)."""
    features = load_features(root)
    feat = find_feature(features, args.unit)
    if unit_state(load_state(root), args.unit)["tries"] > 0:
        raise RefusedError(f"{args.unit}: criteria must be confirmed before the first build try")
    feat["verifier_confirmed"] = now_utc()
    write_json(team_dir(root) / "features.json", features)
    return f"{args.unit} criteria confirmed checkable"


def cmd_reopen(root: Path, args: argparse.Namespace) -> str:
    """Send an accepted feature back to the build loop (a review finding to fix); keeps its try count."""
    reason = args.reason.strip()
    if not reason:
        raise RefusedError("reopen needs --reason naming the finding")
    features = load_features(root)
    feat = find_feature(features, args.unit)
    feat["passes"] = False
    feat.pop("accepted", None)
    state = load_state(root)
    unit_state(state, args.unit)["status"] = "open"
    write_json(team_dir(root) / "features.json", features)
    write_json(team_dir(root) / "state.json", state)
    append_line(team_dir(root) / "progress.md", f"- {now_utc()} reopened {args.unit}: {reason}")
    return f"{args.unit} reopened"


def is_zero(value: Any) -> bool:
    return type(value) is int and value == 0


def criterion_key(c: dict[str, Any]) -> str:
    return str(c.get("id") or c.get("text"))


def validate_verdict(v: Any, feat: dict[str, Any]) -> None:
    unit = feat["id"]
    if not isinstance(v, dict):
        raise RefusedError("verdict must be a JSON object")
    if v.get("unit") != unit:
        raise RefusedError(f"verdict is for {v.get('unit')!r}, not {unit}")
    if v.get("verdict") != "PASS":
        raise RefusedError(f"verdict is {v.get('verdict')!r}; only PASS is accepted")
    impl, ver = v.get("implementer"), v.get("verifier")
    if not impl or not ver or impl == ver:
        raise RefusedError("implementer and verifier must both be named and must differ")
    if not isinstance(v.get("commit"), str) or not v["commit"]:
        raise RefusedError("verdict must name the commit it checked")
    checks = v.get("checks")
    if not isinstance(checks, list) or not checks:
        raise RefusedError("verdict needs at least one check")
    for c in [*checks, v.get("held_out")]:
        if not isinstance(c, dict) or not isinstance(c.get("command"), str) or not c["command"]:
            raise RefusedError("every check and the held_out check need a command")
        if not is_zero(c.get("exit_code")):
            raise RefusedError(f"a PASS needs integer exit code 0 on every check: {c['command']}")
    checked = {str(c.get("criterion")) for c in checks}
    missing = [criterion_key(c) for c in feat.get("criteria", []) if criterion_key(c) not in checked]
    if missing:
        raise RefusedError(f"verdict has no check for criteria: {'; '.join(missing)}")


def cmd_accept(root: Path, args: argparse.Namespace) -> str:
    tree = Path(args.tree)
    problems = oracle_problems(root, tree)
    if problems:
        raise RefusedError("oracle changed; no feature can be accepted:\n" + "\n".join(problems))
    expected = verdict_path(root, args.unit)
    vpath = Path(os.path.abspath(args.verdict))  # noqa: PTH100 - must not follow symlinks
    if vpath != expected:
        raise RefusedError(f"the verdict must be .agent_team/verdicts/{args.unit}.json in the main checkout")
    for part in (expected, *expected.parents):
        if part == root.parent:
            break
        if part.is_symlink():
            raise RefusedError(f"{part} is a symlink; a verdict must be a real file written by the verifier")
    features = load_features(root)
    feat = find_feature(features, args.unit)
    state = load_state(root)
    if unit_state(state, args.unit)["status"] == "blocked" and not gate_after(state, f"unblock-{args.unit}", None):
        raise RefusedError(f"{args.unit} is blocked by the runner; the founder must say yes first (gate unblock-{args.unit})")
    if not feat.get("verifier_confirmed"):
        raise RefusedError(f"{args.unit}: criteria were never confirmed checkable (team_state.py confirm)")
    verdict = read_json(vpath)
    validate_verdict(verdict, feat)
    head = git_head(tree)
    if verdict["commit"] != head:
        raise RefusedError(f"verdict checked {verdict['commit']}, but the worktree is at {head}")
    feat["passes"] = True
    feat["accepted"] = {"at": now_utc(), "verdict_sha256": sha256(vpath), "commit": head}
    unit_state(state, args.unit)["status"] = "accepted"
    state["since_accept"] = 0
    write_json(team_dir(root) / "features.json", features)
    write_json(team_dir(root) / "state.json", state)
    return f"{args.unit} accepted at {head}"


def cmd_note(root: Path, args: argparse.Namespace) -> str:
    name = "decisions.md" if args.decision else "progress.md"
    append_line(team_dir(root) / name, f"- {now_utc()} {args.text}")
    return f"noted in {name}"


def cmd_status(root: Path, args: argparse.Namespace) -> str:
    state = load_state(root)
    features = load_features(root)["features"]
    try:
        oracle = oracle_problems(root)
    except RefusedError as exc:
        oracle = [str(exc)]
    summary = {
        "stage": state.get("stage"),
        "baseline_commit": state.get("baseline_commit"),
        "total_tries": state["total_tries"],
        "budget": state["budget"],
        "features": [
            {
                "id": f["id"],
                "passes": f.get("passes"),
                **{k: unit_state(state, f["id"])[k] for k in ("status", "tries")},
            }
            for f in features
        ],
        "review_rounds": state.get("review_rounds", {}),
        "since_accept": state.get("since_accept", 0),
        "gates": [g["name"] for g in state["gates"]],
        "oracle": oracle or "intact",
    }
    if args.json:
        return json.dumps(summary, indent=2)
    lines = [
        f"stage: {summary['stage']}  tries: {summary['total_tries']}/{state['budget']['max_total_tries']}",
        f"oracle: {'intact' if not oracle else '; '.join(oracle)}",
        f"gates: {', '.join(summary['gates']) or 'none'}",
    ]
    for f in summary["features"]:
        lines.append(f"  {f['id']}: passes={f['passes']} status={f['status']} tries={f['tries']}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Agent team runner (see method-agent-team).")
    ap.add_argument("--root", help="project root (default: $CLAUDE_PROJECT_DIR or the current directory)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init")
    p.add_argument("--baseline")
    p = sub.add_parser("stage")
    p.add_argument("name")
    p = sub.add_parser("load-features")
    p.add_argument("path")
    p.add_argument("--replace", action="store_true")
    p = sub.add_parser("freeze")
    p.add_argument("--glob", action="append", required=True)
    p.add_argument("--replace", action="store_true")
    p = sub.add_parser("check-oracle")
    p.add_argument("--tree", help="check files in this checkout (the implementer's worktree)")
    p = sub.add_parser("iter")
    p.add_argument("unit")
    p.add_argument("--result", choices=["pass", "fail"], required=True)
    p.add_argument("--first-error")
    p = sub.add_parser("review")
    p.add_argument("round_id", help="a feature id, or SPEC / RELEASE for whole-change reviews")
    p = sub.add_parser("confirm")
    p.add_argument("unit")
    p = sub.add_parser("reopen")
    p.add_argument("unit")
    p.add_argument("--reason", required=True)
    p = sub.add_parser("gate")
    p.add_argument("name")
    p.add_argument("--quote", required=True)
    p = sub.add_parser("accept")
    p.add_argument("unit")
    p.add_argument("--verdict", required=True)
    p.add_argument("--tree", required=True, help="the worktree the verdict was given on")
    p = sub.add_parser("note")
    p.add_argument("text")
    p.add_argument("--decision", action="store_true")
    p = sub.add_parser("status")
    p.add_argument("--json", action="store_true")
    return ap


COMMANDS = {
    "init": cmd_init,
    "stage": cmd_stage,
    "load-features": cmd_load_features,
    "freeze": cmd_freeze,
    "check-oracle": cmd_check_oracle,
    "iter": cmd_iter,
    "review": cmd_review,
    "confirm": cmd_confirm,
    "reopen": cmd_reopen,
    "gate": cmd_gate,
    "accept": cmd_accept,
    "note": cmd_note,
    "status": cmd_status,
}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = Path(args.root or os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd()).resolve()
    try:
        print(COMMANDS[args.cmd](root, args))
    except BlockedError as exc:
        print(f"BLOCKED: {exc}")
        return EXIT_BLOCKED
    except RefusedError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return EXIT_REFUSED
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"REFUSED: unexpected {type(exc).__name__}: {exc}", file=sys.stderr)
        return EXIT_REFUSED
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
