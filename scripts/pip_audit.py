#!/usr/bin/env python3
"""pip-audit over every hashed lock, with the advisories accepted for now in services/pip-audit-ignore.txt.

An entry stops counting on its expiry date, so the audit turns red again and someone has to look: a fixed release may
exist by then. Run it with `scripts/ci_local.sh pip-audit`; `--list` only prints the ignores still in force."""
from __future__ import annotations

import datetime as dt
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

SERVICES = Path(__file__).resolve().parent.parent / "services"
IGNORES = SERVICES / "pip-audit-ignore.txt"
MAX_DAYS = 60  # further ahead than this is not "narrow and expiring"


@dataclass(frozen=True)
class Ignore:
    advisory: str
    expires: dt.date
    reason: str


def parse(text: str, today: dt.date) -> list[Ignore]:
    """Lines of `<advisory id> <expires YYYY-MM-DD> <reason>`; a line that says less, or too far ahead, is an error."""
    entries = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split(maxsplit=2)
        if len(parts) != 3:
            raise ValueError(f"line {number}: want `<advisory> <YYYY-MM-DD> <reason>`")
        entry = Ignore(parts[0], dt.date.fromisoformat(parts[1]), parts[2])
        if (entry.expires - today).days > MAX_DAYS:
            raise ValueError(f"line {number}: {entry.advisory} expires more than {MAX_DAYS} days from now")
        entries.append(entry)
    return entries


def in_force(entries: list[Ignore], today: dt.date) -> list[Ignore]:
    return [entry for entry in entries if today < entry.expires]


def main(argv: list[str]) -> int:
    today = dt.datetime.now(dt.timezone.utc).date()  # noqa: UP017 (also runs on Python 3.9)
    entries = parse(IGNORES.read_text(), today)
    active = in_force(entries, today)
    for entry in entries:
        state = f"ignored until {entry.expires}" if entry in active else f"EXPIRED {entry.expires}, not ignored"
        print(f"{entry.advisory}: {state}: {entry.reason}", flush=True)
    if argv == ["--list"]:
        return 0
    tool = shutil.which("pip-audit")
    if not tool:
        print("pip-audit not found (scripts/ci_local.sh pip-audit installs it)", file=sys.stderr)
        return 2
    flags = [flag for entry in active for flag in ("--ignore-vuln", entry.advisory)]
    failed = 0
    for lock in sorted(SERVICES.glob("requirements*.lock")):
        print(f"-- {lock.name}", flush=True)
        failed |= subprocess.run([tool, "--disable-pip", "--require-hashes", "-r", str(lock), *flags], check=False).returncode
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
