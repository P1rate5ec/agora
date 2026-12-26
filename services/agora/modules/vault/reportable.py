"""Tables with text in this module and why none of them needs its own report (moderation/content.py)."""
from __future__ import annotations

_LOCKED = "encrypted on the member's device: Agora cannot read it. The person who shared it is reported from their profile"
NOT_SHOWN = {t: _LOCKED for t in ("vault_backups", "vault_entries", "vault_recovery_responses", "vault_recovery_shares", "vault_shares")} | {"vault_key_history": "keys", "vault_key_verifications": "keys", "vault_keys": "keys", "vault_recovery_sets": "keys"}
