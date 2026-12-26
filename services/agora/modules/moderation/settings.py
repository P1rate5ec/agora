"""Operator settings of the staff tools, read on every call (process environment). A value that cannot be read falls back
to the safe side, and lengths and limits are clamped so that a typing error cannot turn a short measure into a long one."""
from __future__ import annotations

import os
from dataclasses import dataclass


def _number(name: str, default: int, low: int, high: int) -> int:
    try:
        return min(high, max(low, int(os.environ.get(name, "").strip() or default)))
    except ValueError:
        return default


def _word(name: str, default: str) -> str:
    return os.environ.get(name, "").strip().lower() or default


@dataclass(frozen=True)
class FreezeSettings:
    who: str  # off | admin | moderator (moderator includes admins)
    hours: int
    per_day: int  # freezes one staff member may start in 24 hours
    all_per_day: int  # freezes all moderators together may start in 24 hours (admins are not held up by it)
    repeat_days: int  # the same staff member may not freeze the same account again this soon


def freeze() -> FreezeSettings:
    who = _word("AGORA_STAFF_FREEZE", "off")
    return FreezeSettings(who if who in ("admin", "moderator") else "off",
                          _number("AGORA_STAFF_FREEZE_HOURS", 72, 1, 168),
                          _number("AGORA_STAFF_FREEZE_PER_DAY", 5, 1, 50),
                          _number("AGORA_STAFF_FREEZE_ALL_PER_DAY", 20, 1, 200),
                          _number("AGORA_STAFF_FREEZE_REPEAT_DAYS", 7, 0, 90))


# ---- new accounts (newcomers.py)
def new_account_hours() -> int:
    return _number("AGORA_NEW_ACCOUNT_HOURS", 72, 0, 24 * 90)


# ---- evidence kept for serious reports (evidence.py)
EVIDENCE_MAX_DAYS = 365


def evidence_on() -> bool:
    """Off unless switched on: the privacy page has to say first that a copy may be kept."""
    return _word("AGORA_EVIDENCE_HOLD", "off") in ("on", "1", "yes", "true")


def evidence_days() -> int:
    return _number("AGORA_EVIDENCE_DAYS", 30, 1, EVIDENCE_MAX_DAYS)


def evidence_reasons() -> frozenset[str]:
    raw = _word("AGORA_EVIDENCE_REASONS", "minor,violence")
    return frozenset(r.strip() for r in raw.split(",") if r.strip())


# ---- known-image matching (imagescan.py)
def image_scan() -> str:
    """off | the name of a matching service. An unknown name counts as a service that does not answer."""
    value = _word("AGORA_IMAGE_SCAN", "off")
    return "off" if value in ("off", "0", "no", "false") else value


def image_scan_allows_on_error() -> bool:
    return _word("AGORA_IMAGE_SCAN_ON_ERROR", "hold") == "allow"


def image_scan_credentials() -> tuple[str, str]:
    return os.environ.get("AGORA_ARACHNID_USERNAME", "").strip(), os.environ.get("AGORA_ARACHNID_PASSWORD", "").strip()
