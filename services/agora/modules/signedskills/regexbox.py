"""Author-written regular expressions run in a separate short-lived process with a time limit: a pattern that never
finishes ends there and not in the web server."""
from __future__ import annotations

import json
import subprocess
import sys

MAX_PATTERN = 200
TIMEOUT_SECONDS = 2.0
_CODE = """
import json, re, sys
try:
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024,) * 2)
except Exception:
    pass
pattern, text = json.load(sys.stdin)
try:
    p = re.compile(pattern)
except Exception:
    print("invalid"); sys.exit()
print("match" if p.search(text) else "none")
"""


def search(pattern: str, text: str) -> str:
    """match | none | invalid | slow"""
    if len(pattern) > MAX_PATTERN:
        return "invalid"
    try:
        r = subprocess.run([sys.executable, "-I", "-S", "-c", _CODE], input=json.dumps([pattern, text]),
                           capture_output=True, text=True, timeout=TIMEOUT_SECONDS, check=False, env={})
    except subprocess.TimeoutExpired:
        return "slow"
    out = r.stdout.strip()
    return out if out in ("match", "none", "invalid") else "slow"
