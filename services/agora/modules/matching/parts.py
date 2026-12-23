"""Which parts of a profile matching can read, and when there are enough of them to match on."""
from __future__ import annotations

# In the order they help most. `works` are imported papers; the others are profile fields.
PARTS = ("fields", "topics", "methods", "bio", "open_questions", "works")
AREA = frozenset({"fields", "topics", "works"})  # what the member works on
ENOUGH = 3


def filled(profile: dict | None, n_works: int = 0) -> set[str]:
    p = profile or {}
    out = {name for name in PARTS if name != "works" and p.get(name)}
    return out | ({"works"} if n_works else set())


def substantial(have: set[str]) -> bool:
    """A field, topic or paper that says what they work on, and at least `ENOUGH` parts in all."""
    return bool(have & AREA) and len(have) >= ENOUGH
