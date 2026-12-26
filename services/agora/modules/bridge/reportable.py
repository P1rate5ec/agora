"""Tables with text in this module and why none of them needs its own report (moderation/content.py)."""
from __future__ import annotations

NOT_SHOWN = {t: "connections to the chat and feed services" for t in ("bridge_cursors", "bridge_mastodon_tokens", "bridge_webhook_deliveries")}
