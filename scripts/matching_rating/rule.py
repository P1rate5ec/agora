"""The decision rule, fixed before any rating is collected. PREREGISTRATION.md says the same in words.

`build` stores a fingerprint of this file and of PREREGISTRATION.md in the answer key; `analyze` says so at the top
of its report when either has changed since the pages were made.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

RULE_VERSION = 1

ARMS = ("current", "words", "coauthor", "random")
ARM_NAMES = {
    "current": "Current defaults",
    "words": "Word matching only",
    "coauthor": "Shared co-authors only",
    "random": "Random (same field)",
}

USEFUL_FROM = 4  # ratings 4 and 5 count as "worth a conversation"
PRIMARY = (("current", "random"), ("current", "words"))
SECONDARY = (("coauthor", "words"), ("coauthor", "random"), ("words", "random"))
ALPHA = 0.025  # per primary comparison: 0.05 shared between the two
MIN_RATERS = 12  # raters who must contribute to a comparison
MIN_ITEMS = 3  # judged people a rater needs in a list for that list to count for them
MIN_DIFFERENCE = 0.10  # smallest difference worth acting on (share of suggestions)
MIN_SAME_SIDE = 0.70  # share of repeated items answered on the same side (useful or not) both times
MIN_REPEAT_PAIRS = 20
BAR = 0.60  # share of current-default suggestions "worth a conversation" that the project aims for
BOOTSTRAP_REPS = 20_000
BOOTSTRAP_SEED = 1

_FILES = ("rule.py", "PREREGISTRATION.md")


def fingerprint() -> str:
    h = hashlib.sha256()
    for name in _FILES:
        h.update((Path(__file__).parent / name).read_bytes())
    return h.hexdigest()
