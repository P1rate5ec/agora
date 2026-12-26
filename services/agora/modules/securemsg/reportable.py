"""Tables with text in this module and why none of them needs its own report (moderation/content.py)."""
from __future__ import annotations

_LOCKED = "encrypted on the members' devices: Agora cannot read it. A member reports from the conversation and sends the text along"
NOT_SHOWN = {
    "securemsg_messages": _LOCKED, "securemsg_deliveries": _LOCKED, "securemsg_devices": "keys, and a name only the owner sees",
    "securemsg_key_events": "keys",
    "securemsg_key_owners": "fingerprints of keys",
}
