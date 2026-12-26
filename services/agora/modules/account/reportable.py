"""Tables with text in this module and why none of them needs its own report (moderation/content.py)."""
from __future__ import annotations

NOT_SHOWN = {t: "sign-in and set-up data" for t in ("account_erasure_steps", "account_feed_links", "account_provisioning",
                                                    "account_terms_acceptances")} | {"account_webhook_replays": "fingerprints of calls"}
