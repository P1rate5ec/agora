"""Tables with text in this module and why none of them needs its own report (moderation/content.py)."""
from __future__ import annotations

NOT_SHOWN = {t: "staff only" for t in ("tripwire_decoy_groups", "tripwire_hits", "tripwire_honeytokens", "tripwire_switches")}
