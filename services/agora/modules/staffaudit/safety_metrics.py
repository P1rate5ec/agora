"""Counts of safety checks that failed closed (Kimi H5 note: until now these were only log lines).

Every module logs `safety_check_failed check=<name>` when a block, age, contact or visibility rule could not be
evaluated and the request was therefore refused or its result hidden. A logging handler on the `agora` logger counts
those lines by check name: no message arguments, member ids or request data are kept, only the name and two
timestamps. The counts are per API or worker process and start at zero on restart (a shared store or a metrics
endpoint needs a core facility); they tell staff that a safety dependency is failing, which a log search also shows.
"""
from __future__ import annotations

import logging
import re
import threading
from collections import Counter
from datetime import UTC, datetime
from typing import Any

MARK = "safety_check_failed"
_CHECK = re.compile(r"safety_check_failed check=([a-z0-9_]{1,48})")
_lock = threading.Lock()
_counts: Counter[str] = Counter()
_first: dict[str, datetime] = {}
_last: dict[str, datetime] = {}
_started = datetime.now(UTC)


class _Handler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = record.msg if isinstance(record.msg, str) else ""
            if MARK not in msg:
                return
            m = _CHECK.search(msg)
            name = m.group(1) if m else "unnamed"
            now = datetime.now(UTC)
            with _lock:
                _counts[name] += 1
                _first.setdefault(name, now)
                _last[name] = now
        except Exception:  # noqa: BLE001 - counting must never break the request that logged
            self.handleError(record)


_handler = _Handler(level=logging.INFO)


def install() -> None:
    """Idempotent: attach the counter to the `agora` logger (every module logs below it)."""
    root = logging.getLogger("agora")
    if _handler not in root.handlers:
        root.addHandler(_handler)


def reset() -> None:
    """Tests only."""
    with _lock:
        _counts.clear()
        _first.clear()
        _last.clear()


def snapshot() -> dict[str, Any]:
    with _lock:
        checks = [{"check": k, "count": n, "first_at": _first[k].isoformat(), "last_at": _last[k].isoformat()}
                  for k, n in sorted(_counts.items(), key=lambda kv: (-kv[1], kv[0]))]
    return {"since": _started.isoformat(), "scope": "this process", "total": sum(c["count"] for c in checks),
            "checks": checks}
