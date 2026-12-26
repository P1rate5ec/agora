"""Private video rooms, through the shared signer `agora.core.meetings` (see its docstring for the claims). Room
names are random; with AGORA_JITSI_APP_SECRET set, each of the two people gets their own short-lived signed link and
the video server admits no guests. In production without that secret no call is offered at all.
LiveKit is a later option: swap `room_for` for a LiveKit minter with the same shape.
"""
from __future__ import annotations

import os

from agora.core import meetings
from agora.core.config import get_settings
from agora.core.errors import Conflict


def ensure_available() -> None:
    """Refuse honestly rather than hand out a link that anyone could open (or that would not open)."""
    if get_settings().is_production and not os.environ.get("AGORA_JITSI_APP_SECRET", ""):
        raise Conflict("Video calls are not set up on this server yet, so help sessions cannot start.")


def new_room_name() -> str:
    return meetings.new_room("oms")


def room_for(room: str, user_id: str, display_name: str, moderator: bool, recording: bool) -> dict:
    ensure_available()
    j = meetings.join_url(room, user_id, display_name, moderator, features={"recording": recording})
    hash_cfg = "#config.startWithVideoMuted=false&config.fileRecordingsEnabled=" + ("true" if recording else "false")
    return {"provider": "jitsi", "room": j["room"], "url": j["url"] + hash_cfg, "jwt": j["jwt"],
            "jwt_expires_minutes": j["expires_in_s"] // 60 if j["jwt"] else None, "camera_hint": "rear",
            "recording_allowed": recording}
