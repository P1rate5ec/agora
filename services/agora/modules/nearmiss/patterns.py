"""Runs a member's regular expression against an agent's output. The pattern was written by someone in another group
and Python's engine can take for ever on a hostile one, so it runs in a process of its own that is stopped in time."""
from __future__ import annotations

import json
import subprocess
import sys

MAX_PATTERN = 300
MAX_OUTPUT = 200_000
SECONDS = 5.0
_CODE = ("import json,re,sys\n"
         "d=json.load(sys.stdin)\n"
         "print(int(any(re.search(p,d['t']) for p in d['p'])))")


def found(patterns: list[str], output: str) -> bool:
    """Whether any pattern matches. A pattern that cannot be answered in time counts as a match: the property "this
    must not appear" is then not proven."""
    if not patterns:
        return False
    if len(output) > MAX_OUTPUT or any(len(p) > MAX_PATTERN for p in patterns):
        return True
    try:
        done = subprocess.run([sys.executable, "-I", "-c", _CODE], input=json.dumps({"p": patterns, "t": output}),
                              capture_output=True, text=True, timeout=SECONDS, env={}, check=False)
    except subprocess.TimeoutExpired:
        return True
    return done.returncode != 0 or done.stdout.strip() != "0"
