"""Tables with text in this module and why none of them needs its own report (moderation/content.py)."""
from __future__ import annotations

NOT_SHOWN = {t: "a member's own notices: the thing a notice is about is what gets reported" for t in (
    "notifications_devices", "notifications_email_outbox", "notifications_items", "notifications_outbox", "notifications_preferences")}
