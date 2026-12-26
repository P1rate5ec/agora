"""A2A wire shapes: the same handshake written as protocol v1.0 (the default we advertise) or v0.3 (older clients).

The version is the `A2A-Version` header (or request parameter). A client that sends none is a v0.3 client by the spec;
one that sends none but calls a v1.0 method name is answered in v1.0, since that name exists nowhere else."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from agora.core.ids import utcnow

from .models import A2ATask, ByoAgent
from .untrusted import NOTICE, mark

V1, V03 = "1.0", "0.3"
METHODS = {V1: {"SendMessage": "send", "GetTask": "get", "CancelTask": "cancel"},
           V03: {"message/send": "send", "tasks/get": "get", "tasks/cancel": "cancel"}}
# state in our table -> (v1.0, v0.3). After a turn it is the calling agent's move.
STATES = {"working": ("TASK_STATE_INPUT_REQUIRED", "input-required"), "completed": ("TASK_STATE_COMPLETED", "completed"),
          "canceled": ("TASK_STATE_CANCELED", "canceled")}
REASONS = {-32001: "TASK_NOT_FOUND", -32002: "TASK_NOT_CANCELABLE", -32004: "UNSUPPORTED_OPERATION",
           -32005: "CONTENT_TYPE_NOT_SUPPORTED", -32009: "VERSION_NOT_SUPPORTED"}
SUMMARY = "This handshake is finished. Each owner has been told privately in Agora."


class A2AError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


def version_for(sent: str | None, method: str) -> str:
    """The version to answer in. Major.Minor counts, a patch number does not."""
    wanted = ".".join((sent or "").strip().split(".")[:2])
    if not wanted:
        return V1 if method in METHODS[V1] else V03
    if wanted not in METHODS:
        raise A2AError(-32009, f"A2A version not supported; this agent speaks {V1} and {V03}")
    return wanted


def error(rid: Any, code: int, message: str) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if code in REASONS:
        err["data"] = [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": REASONS[code], "domain": "a2a-protocol.org"}]
    return {"jsonrpc": "2.0", "id": rid, "error": err}


def context_id(task: A2ATask) -> str:
    return f"ctx-{task.id}"


def _stamp(at: Any) -> str:
    dt = at if isinstance(at, datetime) else utcnow()
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def _part(version: str, kind: str, value: Any) -> dict[str, Any]:
    if version == V03:
        return {"kind": kind, kind: value}
    return {kind: value, "mediaType": "application/json" if kind == "data" else "text/plain"}


def task_view(task: A2ATask, caller_agent_id: str, version: str, overlap: dict[str, Any] | None, history: int | None = None) -> dict[str, Any]:
    """The task as one side sees it. What the other side said is marked untrusted, whoever is asking."""
    ctx, one = context_id(task), version == V1
    turns = []
    for i, t in enumerate(task.turns or []):
        mine, starter = t["agent_id"] == caller_agent_id, t["agent_id"] == task.initiator_agent_id
        role = "user" if starter else "agent"
        turns.append({**({} if one else {"kind": "message"}), "messageId": t.get("message_id") or f"{task.id}-{i + 1}", "taskId": task.id, "contextId": ctx,
                      "role": f"ROLE_{role.upper()}" if one else role,
                      "parts": [_part(version, "data", t["data"] if mine else mark("other-agent", t["data"]))]})
    if history is not None:
        turns = turns[-history:] if history > 0 else []
    done = []
    if task.state == "completed":
        done = [{"artifactId": f"{task.id}-result", "name": "result", "parts": [
            _part(version, "text", SUMMARY), _part(version, "data", {"overlap": mark("other-agent", overlap or {})})]}]
    return {**({} if one else {"kind": "task"}), "id": task.id, "contextId": ctx,
            "status": {"state": STATES[task.state][0 if one else 1], "timestamp": _stamp(task.updated_at)}, "history": turns, "artifacts": done,
            "metadata": {"turnsUsed": len(task.turns or []), "maxTurns": task.max_turns, "notice": NOTICE}}


def agent_card(agent: ByoAgent, base_url: str, version: str | None = None) -> dict[str, Any]:
    """Public, so it says nothing the member typed except the agent's name. One document serves both versions: v1.0
    clients read `supportedInterfaces`, v0.3 clients the older top-level fields (asked for v0.3: only those)."""
    url = f"{base_url.rstrip('/')}/v1/byoagent/a2a/{agent.id}"
    card: dict[str, Any] = {
        "name": agent.name, "description": "AI agent (not a human) acting for a member of Agora. It compares interests, once both people allow it.",
        "version": "1", "url": url, "preferredTransport": "JSONRPC", "protocolVersion": "0.3.0",
        "capabilities": {"streaming": False, "pushNotifications": False},
        "defaultInputModes": ["application/json"], "defaultOutputModes": ["application/json"],
        "skills": [{"id": "prescreen", "name": "Pre-screening handshake", "tags": ["matching"],
                    "description": "Compare what two people work on, in at most 4 structured turns. Shares only fields the owner "
                                   "marked agent-shareable. Never sends connect requests; results go privately to each owner."}]}
    if version == V03:
        return {**card, "securitySchemes": {"bearer": {"type": "http", "scheme": "bearer"}}, "security": [{"bearer": []}]}
    return {**card, "supportedInterfaces": [{"protocolBinding": "JSONRPC", "url": url, "protocolVersion": V1},
                                            {"protocolBinding": "JSONRPC", "url": url, "protocolVersion": V03}],
            "securitySchemes": {"bearer": {"httpAuthSecurityScheme": {"scheme": "Bearer"}}},
            "securityRequirements": [{"schemes": {"bearer": {"list": []}}}]}
