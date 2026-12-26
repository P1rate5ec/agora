"""What members write here that others can see: how it is reported, read by staff and taken down (moderation/content.py)."""
from __future__ import annotations

from agora.modules.moderation.api import Surface, Waiting

from .models import ExportRequest, OperatorTask

SURFACES = [Surface("export", "Request to export a workspace", ExportRequest, text=("note",), author="user_id")]
NOT_SHOWN = {
    "workspaces_mesh_devices": "a device's name, seen by its owner and the group's admins, who can remove it",
    "workspaces_workspaces": "choices from fixed lists and addresses made by Agora", "workspaces_charges": "payment data",
    "workspaces_events": "the workspace's own log", "workspaces_keys": "keys", "workspaces_operator_tasks": "staff only",
    "workspaces_own_servers": "a form of choices, and reports from the machine",
}
WAITING = [Waiting("Server tasks", OperatorTask, lambda: [OperatorTask.status == "pending"], admin=True)]
