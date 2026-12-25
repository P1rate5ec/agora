"""Reddit-style ranking, computed from stored counts only (no per-person data, no AI).

- `hot`: log10 of the net score plus a time term, so a post needs ten times the votes to hold its place 12.5 hours
  later (45000 s per order of magnitude, Reddit's published constant). Stored on the row and refreshed on every vote.
- `best` (comments): the lower bound of the Wilson score interval for the share of up votes (z = 1.281551565545,
  80% confidence), so 5 up / 0 down beats 50 up / 40 down and a brand-new comment is not buried for ever.
- `controversial`: many votes, close to an even split.
"""
from __future__ import annotations

import math
import re
from datetime import UTC, datetime

from .scripts import joined

EPOCH = datetime(2026, 1, 1, tzinfo=UTC)
SECONDS_PER_DECADE = 45000.0
Z = 1.281551565545
_LEGACY = re.compile(r"[^a-z0-9]+")


def _aware(dt: datetime | None) -> datetime:
    if dt is None:
        return EPOCH
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def hot(score: int, created_at: datetime | None) -> float:
    order = math.log10(max(abs(score), 1))
    sign = 1 if score > 0 else -1 if score < 0 else 0
    return round(sign * order + (_aware(created_at) - EPOCH).total_seconds() / SECONDS_PER_DECADE, 7)


def best(ups: int, downs: int) -> float:
    n = ups + downs
    if n == 0:
        return 0.0
    p = ups / n
    return (p + Z * Z / (2 * n) - Z * math.sqrt((p * (1 - p) + Z * Z / (4 * n)) / n)) / (1 + Z * Z / n)


def controversial(ups: int, downs: int) -> float:
    if ups <= 0 or downs <= 0:
        return 0.0
    magnitude = ups + downs
    balance = downs / ups if ups > downs else ups / downs
    return magnitude ** balance


def slug(field: str) -> str:
    """Community slug for a field: "Marine Biology" -> "marine-biology" (shown as a/marine-biology), accents folded,
    other scripts kept."""
    return joined(field or "", "", 64)


def legacy_slug(field: str) -> str:
    """The slug older links carry for a field with accents ("Génétique" -> "g-n-tique")."""
    return _LEGACY.sub("-", (field or "").lower()).strip("-")[:64]
