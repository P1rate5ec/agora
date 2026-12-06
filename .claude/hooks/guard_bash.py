#!/usr/bin/env python3.11
"""PreToolUse guard for Bash: human gates become a prompt for the founder; destructive commands are denied.

Installed for every agent in `.claude/settings.json`, and again with `--role <name>` in each
specialist's frontmatter so specialists cannot change runner state or frozen files from the shell.
A pattern list is a tripwire, not a wall: a determined command can evade it. That is why the runner
also checks hashes, and why the reviewer reads the diff. Any crash denies (and the hook entries set
`onFailure: block`). Standard library only, no network.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

DENY = [
    (r"\bgit\s+add\s+(?:\.(?:\s|$)|-A\b|--all\b)", "stage explicit paths, never everything"),
    (r"\bgit\s+reset\s+--hard\b", "destructive reset is forbidden"),
    (r"\bgit\s+checkout\s+(?:--\s+)?\.(?:\s|$)", "broad checkout discards work"),
    (r"\bgit\s+clean\s+-\w*f", "git clean deletes untracked work"),
    (r"\bgit\b.*\bpush\b.*(?:--force\b|--force-with-lease\b|\s-f\b|\s\+\S)", "force push is forbidden"),
    (r"\bgit\s+commit\b.*--no-verify\b", "hooks may not be skipped"),
    (r"\brm\s+(?:-\w+\s+)*(?:/|~/?|\$HOME/?|\$\{HOME\}/?)\*?(?:\s|$)", "recursive delete of a root or home folder"),
]
ASK = [
    r"\bgit\b(?:\s+-\S+(?:\s+[^-\s]\S*)?)*\s+push\b",
    r"\bgh\s+pr\s+(?:create|merge|close|ready)\b",
    r"\bgh\s+release\b",
    r"\bgh\s+repo\s+(?:create|delete|edit)\b",
    r"\bgh\s+api\b.*(?:-X\s*|--method[=\s]+)(?:PUT|POST|PATCH|DELETE)\b",
    r"\b(?:npm|pnpm|yarn|uv|twine|cargo|poetry|gem)\s+(?:publish|upload|push)\b",
    r"\b(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?(?:deploy|release|publish)\b",
    r"\bmake\s+(?:deploy|release|publish|ship)\b",
    r"\bdocker\s+push\b",
    r"\bkubectl\s+(?:apply|delete|rollout|scale|edit|patch)\b",
    r"\bterraform\s+(?:apply|destroy)\b",
    r"\bhelm\s+(?:install|upgrade|uninstall)\b",
    r"\bfly(?:ctl)?\s+(?:deploy|secrets)\b",
    r"\bvercel\b.*(?:--prod|deploy)",
    r"\bnetlify\s+deploy\b",
    r"\brailway\s+up\b",
    r"\bsupabase\s+(?:db\s+push|secrets\s+set|functions\s+deploy)\b",
    r"\bmigrate\s+deploy\b",
    r"\b(?:psql|mysql|mongosh)\b.*(?:-h|--host)\b",
    r"\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?)://",
    r"\beas\s+(?:submit|build|update)\b",
    r"\bfastlane\b",
    r"\bfirebase\s+deploy\b",
    r"\bwrangler\s+(?:deploy|publish|secret)\b",
    r"\bheroku\b",
    r"\bssh\s",
    r"\bscp\s",
    r"\brsync\b.*\S+:\S*",
    r"\bstripe\s",
    r"\bcurl\b.*(?:-X\s*|--request\s+)(?:PUT|POST|PATCH|DELETE)\b",
]
RUNNER_CALL = re.compile(r"team_state\.py\s+(?:--root\s+\S+\s+)?(\S+)")
RUNNER_READ_ONLY = {"status", "check-oracle"}
RUNNER_FILES = [
    ".agent_team/state.json",
    ".agent_team/features.json",
    ".agent_team/protected.json",
    ".agent_team/policy.json",
]
# A write operator followed, in the same command segment, by the path.
WRITE_OPS = (
    r"(?:>>?|\btee\b|\b(?:cp|mv|ln|install|truncate|rm|dd)\b|\bsed\b[^|;&]*\s-i\S*|\bperl\b[^|;&]*\s-\S*i"
    r"|\bgit\s+(?:checkout|restore)\b)[^|;&]*?"
)
INTERPRETER = re.compile(r"\b(?:python\d*(?:\.\d+)?|node|ruby|perl)\b[^|;&]*(?:open\(|write|unlink|rename|replace)")


def normalize_paths(cmd: str) -> str:
    """Collapse `./` and doubled slashes so `./tests//a.py` matches `tests/a.py`."""
    return re.sub(r"(?<![\w.])\./", "", re.sub(r"/{2,}", "/", cmd))


def writes_to(cmd: str, path: str) -> bool:
    target = re.escape(path)
    return bool(re.search(WRITE_OPS + target, cmd) or re.search(INTERPRETER.pattern + r"[^|;&]*" + target, cmd))


def frozen_paths() -> list[str]:
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path.cwd())
    try:
        data = json.loads((root / ".agent_team" / "protected.json").read_text(encoding="utf-8"))
        return [str(p) for p in data.get("files", {})]
    except (OSError, ValueError, AttributeError):
        return []


def decide_role(cmd: str, role: str) -> tuple[str, str] | None:
    for sub in RUNNER_CALL.findall(cmd):
        if sub not in RUNNER_READ_ONLY:
            return "deny", f"only the orchestrator changes runner state; {role} may run status and check-oracle"
    flat = normalize_paths(cmd)
    if "verdicts/.." in flat:
        return "deny", "path climbs out of .agent_team/verdicts"
    guarded = RUNNER_FILES + frozen_paths()
    if role != "verifier":
        guarded.append(".agent_team/verdicts/")
    candidates = list(guarded)
    for folder in re.findall(r"\bcd\s+(\S+)", flat):
        prefix = folder.strip("/") + "/"
        candidates += [g[len(prefix) :] for g in guarded if g.startswith(prefix)]
    if any(writes_to(flat, c) for c in candidates if c):
        return "deny", "runner files and frozen tests change only through team_state.py or the founder's yes"
    return None


def decide(command: str, role: str | None) -> tuple[str, str] | None:
    """Return (decision, reason) or None to let the normal permission flow apply."""
    cmd = " ".join(command.split())
    for pattern, reason in DENY:
        if re.search(pattern, cmd):
            return "deny", reason
    if role and role != "orchestrator":
        verdict = decide_role(cmd, role)
        if verdict:
            return verdict
    for pattern in ASK:
        if re.search(pattern, cmd):
            return "ask", "human gate: this reaches outside the machine and needs the founder's yes in this session"
    return None


def emit(decision: str, reason: str) -> None:
    out = {"hookEventName": "PreToolUse", "permissionDecision": decision, "permissionDecisionReason": reason}
    json.dump({"hookSpecificOutput": out}, sys.stdout)


def main(argv: list[str] | None = None) -> int:
    try:
        ap = argparse.ArgumentParser()
        ap.add_argument("--role")
        args = ap.parse_args(argv)
        event = json.load(sys.stdin)
        command = str((event.get("tool_input") or {}).get("command") or "")
        result = decide(command, args.role)
    except BaseException as exc:  # noqa: BLE001 - a guard that crashes must deny, never allow
        emit("deny", f"bash guard failed ({type(exc).__name__}); denying")
        return 0
    if result is not None:
        emit(*result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
