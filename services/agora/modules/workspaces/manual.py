"""FlokiNET-style hosting with no API: every action becomes a task for a human operator.

Tasks are rows in `workspaces_operator_tasks`; staff complete them through the admin routes (filling in the IP). The
lifecycle job may ask for the same thing many times, so a task that is still open is never written twice, and what
happened to a server or a snapshot is read from the completed tasks.
"""
from __future__ import annotations

from typing import ClassVar

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import OperatorTask, Workspace
from .providers import InstanceStatus, Plan, Region, Snapshot, VpsProvider


class ManualProvider(VpsProvider):
    name = "manual"
    automatic = False
    windows = True

    REGIONS: ClassVar[list[Region]] = [
        Region("is-rey", "Reykjavik", "IS", "Europe"), Region("ro-buh", "Bucharest", "RO", "Europe"),
        Region("nl-ams", "Amsterdam", "NL", "Europe"), Region("fi-hel", "Helsinki", "FI", "Europe")]
    # Rough FlokiNET-like price points (spec: "from about EUR 8/month"); placeholders until a deal exists.
    PLANS: ClassVar[list[Plan]] = [Plan("manual-small", 1, 2048, 40, 1000), Plan("manual-medium", 2, 4096, 80, 2000)]

    def __init__(self, db: Session, workspace_id: str | None = None):
        self.db = db
        self.workspace_id = workspace_id

    def _tasks(self, action: str) -> list[OperatorTask]:
        return list(self.db.scalars(select(OperatorTask).where(
            OperatorTask.workspace_id == (self.workspace_id or ""), OperatorTask.action == action)
            .order_by(OperatorTask.created_at, OperatorTask.id)))

    def _task(self, action: str, details: dict, match: str) -> str:
        """One open task per action and target (`match` names the detail that identifies the target)."""
        for t in self._tasks(action):
            if t.status == "pending" and (t.details or {}).get(match) == details[match]:
                return t.id
        task = OperatorTask(workspace_id=self.workspace_id or "", provider="manual", action=action, details=details)
        self.db.add(task)
        self.db.flush()
        return task.id

    def _done(self, action: str, match: str, value: str) -> bool:
        return any(t.status == "done" and (t.details or {}).get(match) == value for t in self._tasks(action))

    def list_regions(self) -> list[Region]:
        return list(self.REGIONS)

    def list_plans(self) -> list[Plan]:
        return [Plan(**{**p.__dict__, "regions": [r.id for r in self.REGIONS]}) for p in self.PLANS]

    def create_instance(self, region: str, plan: str, user_data: str, label: str, os_kind: str = "linux") -> str:
        # The operator pastes user_data into the provider's panel; it contains no secrets (see templates.py).
        details = {"region": region, "plan": plan, "label": label, "os": os_kind, "user_data": user_data}
        if os_kind == "windows":  # no setup files: the operator seals the first sign-in to these public keys
            from .provision import recipients

            ws = self.db.get(Workspace, self.workspace_id or "")
            details["recipients"] = recipients(self.db, ws) if ws is not None else []
        return f"manual:{self._task('create', details, 'label')}"

    def find_by_label(self, label: str) -> str | None:
        ids = [f"manual:{t.id}" for t in self._tasks("create") if (t.details or {}).get("label") == label]
        return next((i for i in ids if self.get_status(i).status not in ("destroyed", "failed")), None)

    def get_status(self, instance_id: str) -> InstanceStatus:
        tid = instance_id.removeprefix("manual:")
        task = next((t for t in self._tasks("create") if t.id == tid), None)
        if task is None or self._done("destroy", "instance_id", instance_id):
            return InstanceStatus(instance_id, "destroyed")
        if task.status != "done":
            return InstanceStatus(instance_id, "pending")
        result = task.result or {}
        status = result.get("status", "running")
        moves = sorted((t for a in ("halt", "resume") for t in self._tasks(a)
                        if t.status == "done" and (t.details or {}).get("instance_id") == instance_id),
                       key=lambda t: (t.updated_at, t.id))
        if status == "running" and moves and moves[-1].action == "halt":
            status = "stopped"
        return InstanceStatus(instance_id, status, result.get("main_ip"))

    def snapshot(self, instance_id: str, description: str) -> str:
        return "manual:" + self._task("snapshot", {"instance_id": instance_id, "description": description},
                                      "description")

    def halt(self, instance_id: str) -> None:
        self._task("halt", {"instance_id": instance_id}, "instance_id")

    def resume(self, instance_id: str) -> None:
        self._task("resume", {"instance_id": instance_id}, "instance_id")

    def destroy(self, instance_id: str) -> None:
        if not self._done("destroy", "instance_id", instance_id):
            self._task("destroy", {"instance_id": instance_id}, "instance_id")

    def list_snapshots(self, instance_id: str | None = None) -> list[Snapshot]:
        out = []
        for t in self._tasks("snapshot"):
            d, sid = t.details or {}, f"manual:{t.id}"
            if instance_id not in (None, d.get("instance_id")) or self._done("delete_snapshot", "snapshot_id", sid):
                continue
            out.append(Snapshot(sid, d.get("instance_id"), d.get("description", ""),
                                "complete" if t.status == "done" else "pending"))
        return out

    def delete_snapshot(self, snapshot_id: str) -> None:
        if not self._done("delete_snapshot", "snapshot_id", snapshot_id):
            self._task("delete_snapshot", {"snapshot_id": snapshot_id}, "snapshot_id")
