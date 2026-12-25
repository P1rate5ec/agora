"""Whether Agora has a video service to link to. A server without one (a small install) sets
`AGORA_VIDEO_CALLS=0`: call links are then left out of messages and answers, and the call page finds no meeting.
The stored link stays, so it works again if video is switched on later."""
from __future__ import annotations

import os

from agora.core.config import get_settings


def calls_available() -> bool:
    if os.environ.get("AGORA_VIDEO_CALLS", "").strip().lower() in ("0", "false", "off", "no"):
        return False
    return bool(get_settings().jitsi_base_url.strip())


def shown_link(url: str) -> str | None:
    return url if url and calls_available() else None
