"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface

from .models import ExportRequest, GroundRun, GroundSession, ManifestItem

SURFACES = [
    Surface("session", "Neutral Ground room", GroundSession, text=("purpose",), author="opened_by", other={"meta": "settings"}),
    Surface("file", "File name in a room", ManifestItem, text=("name",), author="user_id",
            within=("session", "session_id")),
    Surface("export", "Request to take a file out", ExportRequest, text=("artifact_name", "summary"), author="requested_by",
            other={"signatures": "who agreed and when"}),
    Surface("run", "Program run in a room", GroundRun, text=("summary", "command", "program", "output_files"), author="requested_by",
            fixed="Both groups read and approved this program, so it stays in the room's record. Act on the account.",
            other={"approvals": "who agreed and when", "info": "settings", "outputs": "names and fingerprints of files"}),
]
NOT_SHOWN = {"neutralground_audit": "the room's own log"}
