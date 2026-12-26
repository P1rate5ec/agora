"""Tables with text in this module and why none of them needs its own report (moderation/content.py)."""
from __future__ import annotations

NOT_SHOWN = {
    "moderation_actions": "written by staff to one member, who can appeal", "moderation_appeals": "between the member and staff",
    "moderation_audit": "staff only", "moderation_evidence": "staff only, encrypted", "moderation_muted_words": "the member's own list",
    "moderation_removed": "encrypted, for putting content back", "moderation_reports": "staff only",
    "moderation_rate_events": "counters",
}
