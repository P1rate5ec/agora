"""Tables with text in this module and why none of them needs its own report (moderation/content.py)."""
from __future__ import annotations

NOT_SHOWN = {
    "matching_answers": "choices from fixed lists", "matching_coauthor_keys": "ids of co-authors", "matching_collisions": "written by Agora",
    "matching_devseed_state": "test data", "matching_fingerprints": "taken from the profile, which is reported",
    "matching_outcomes": "numbers", "matching_weights": "numbers",
}
