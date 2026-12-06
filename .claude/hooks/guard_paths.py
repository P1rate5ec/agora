#!/usr/bin/env python3.11
"""PreToolUse guard for Edit, Write, MultiEdit and NotebookEdit: enforce a role's write policy.

Called from a role file's frontmatter hook as `guard_paths.py --role <name>`. Reads the hook's JSON
on stdin, decides from `.agent_team/policy.json` and `.agent_team/protected.json`, and fails closed:
an unknown role, a missing or broken policy, a path outside the project, or any crash is denied.
Order: frozen files and `always_deny` are absolute; then the role's `deny` (unless its `except`
matches); then the role's `allow`. It sees only edit tools: shell writes are guard_bash's job.
Standard library only, no network.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

WORKTREE_PREFIX = re.compile(r"^\.claude/worktrees/[^/]+/")


def glob_to_regex(pattern: str) -> re.Pattern[str]:
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif pattern[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile(f"^{out}$")


def matches(rel: str, patterns: list[str]) -> bool:
    """Case-insensitive, because the default macOS file system is: `.Agent_Team` is `.agent_team`."""
    return any(glob_to_regex(p.casefold()).match(rel.casefold()) for p in patterns)


def decide(role: str, file_path: str, root: Path) -> str | None:  # noqa: PLR0911 - one return per refusal
    """Return a denial reason, or None to allow."""
    if not file_path:
        return "no file path in the tool call"
    target = Path(file_path)
    target = (target if target.is_absolute() else root / target).resolve()
    try:
        policy: Any = json.loads((root / ".agent_team" / "policy.json").read_text(encoding="utf-8"))
        roles = policy["roles"]
        always_deny = list(policy.get("always_deny", []))
    except (OSError, ValueError, KeyError, TypeError):
        return "write policy .agent_team/policy.json is missing or invalid; denying all writes"
    rule = roles.get(role) if isinstance(roles, dict) else None
    if not isinstance(rule, dict):
        return f"role {role!r} has no write policy"
    try:
        rel = target.relative_to(root).as_posix()
    except ValueError:
        return decide_external(role, target, list(rule.get("external_allow", [])))
    rel = WORKTREE_PREFIX.sub("", rel)
    try:
        protected: Any = json.loads((root / ".agent_team" / "protected.json").read_text(encoding="utf-8"))
        frozen = set(protected.get("files", {}))
    except FileNotFoundError:
        frozen = set()
    except (OSError, ValueError, AttributeError):
        return "protected.json is unreadable; denying all writes"
    if rel.casefold() in {f.casefold() for f in frozen}:
        return f"{rel} is part of the frozen oracle; stop and report BLOCKED: needs a human"
    if matches(rel, always_deny):
        return f"no role may write {rel}"
    if matches(rel, list(rule.get("deny", []))) and not matches(rel, list(rule.get("except", []))):
        return f"role {role} may not write {rel}"
    if not matches(rel, list(rule.get("allow", []))):
        return f"{rel} is outside what role {role} may write"
    return None


def decide_external(role: str, target: Path, allowed: list[str]) -> str | None:
    """Paths outside the project: allowed only where the role lists them (for example the wiki log)."""
    for pattern in allowed:
        base = Path(pattern.split("*", 1)[0].rstrip("/")).expanduser().resolve()
        rest = pattern[len(pattern.split("*", 1)[0]) :]
        try:
            rel = target.relative_to(base).as_posix()
        except ValueError:
            continue
        if (not rest and rel == ".") or (rest and glob_to_regex(rest).match(rel)):
            return None
    return f"{target} is outside the project and not in role {role}'s external_allow list"


def main(argv: list[str] | None = None) -> int:
    try:
        ap = argparse.ArgumentParser()
        ap.add_argument("--role", required=True)
        args = ap.parse_args(argv)
        root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd()).resolve()
        event = json.load(sys.stdin)
        tool_input = event.get("tool_input") or {}
        file_path = str(tool_input.get("file_path") or tool_input.get("notebook_path") or "")
        reason = decide(args.role, file_path, root)
    except BaseException as exc:  # noqa: BLE001 - a guard that crashes must deny, never allow
        reason = f"path guard failed ({type(exc).__name__}); denying"
    if reason is None:
        return 0
    json.dump(
        {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        },
        sys.stdout,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
