"""Routes under /v1/securemsg. User ids, device ids of OTHER people and group ids never appear in URL paths or query
strings, so access logs and proxies cannot record who looked up or talks to whom."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, require_member_human, require_recent_auth
from agora.core.db import get_db
from agora.core.errors import NotFound

from . import envelope, groups, pgpkeys, service

router = APIRouter(prefix="/securemsg", tags=["securemsg"])
DB = Annotated[Session, Depends(get_db)]
Human = Annotated[Principal, Depends(require_member_human)]  # AI agents never hold E2E keys


def _printable(value: str) -> str:
    """Ids never hold control characters (the database refuses some of them)."""
    if not value.isprintable():
        raise ValueError("not a valid id")
    return value


def _without_nul(value: str) -> str:
    return value.replace("\x00", "\ufffd")


Id = Annotated[str, Field(min_length=1, max_length=64), AfterValidator(_printable)]
PathId = Annotated[str, AfterValidator(_printable)]
Proof = Annotated[str, Field(max_length=8000)] | dict[str, Annotated[str, Field(max_length=8000)]]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChallengeIn(Body):
    purpose: Literal["register", "approve", "recover"]


class DeviceIn(Body):
    suite: str = Field(max_length=32)
    bundle: dict | None = None
    openpgp_key: str | None = Field(default=None, max_length=service.MAX_PGP_KEY)
    name: str = Field(default="", max_length=200)
    challenge_id: Id
    proof: Proof


class NameIn(Body):
    name: str = Field(max_length=200)


class KeyIn(Body):
    openpgp_key: str = Field(max_length=service.MAX_PGP_KEY)


class BundleIn(Body):
    bundle: dict


class DeviceRef(Body):
    device_id: Id


class ApproveIn(DeviceRef):
    approver_device_id: Id
    challenge_id: Id
    proof: Proof


class RecoverIn(DeviceRef):
    challenge_id: Id
    proof: Proof


class BundlesQuery(Body):
    user_ids: list[Id] = Field(max_length=50)
    conv: Id | None = None


class HistoryQuery(Body):
    user_id: Id
    conv: Id | None = None
    after_seq: int = Field(default=0, ge=0, le=2**31 - 1)


class ContactsQuery(Body):
    q: str = Field(default="", max_length=100)


class GroupIn(Body):
    user_ids: list[Id] = Field(max_length=50)


class ConvRef(Body):
    conv: Id


class GroupMemberRef(ConvRef):
    user_id: Id


class DeliveryIn(Body):
    device_id: Id
    wrapped_key: dict | None = None


class MessageIn(Body):
    mode: str = Field(max_length=32)
    header: dict
    nonce: str = Field(default="", max_length=32)
    ciphertext: str = Field(max_length=service.MAX_CIPHERTEXT)
    sender_device_id: Id
    deliveries: list[DeliveryIn] = Field(max_length=service.MAX_DELIVERIES)
    expires_in_seconds: int | None = Field(default=None, ge=60, le=366 * 86400)


class FetchIn(DeviceRef):
    limit: int = Field(default=service.PAGE_ITEMS, ge=1, le=service.PAGE_ITEMS)
    after: Annotated[str, AfterValidator(_printable)] | None = Field(default=None, max_length=300)


class AckIn(DeviceRef):
    delivery_ids: list[Id] = Field(max_length=500)


class ReportedMessage(Body):
    conv: Id
    msg: Annotated[str, Field(max_length=66), AfterValidator(_printable)]
    sent: int = Field(ge=0, le=2**53 - 1)
    body: Annotated[str, Field(max_length=20_000), AfterValidator(_without_nul)]


class ReportIn(Body):
    user_id: Id
    reason: Literal["spam", "harassment", "hate", "sexual", "violence", "self_harm", "impersonation", "scam", "minor", "other"]
    note: Annotated[str, AfterValidator(_without_nul)] = Field(default="", max_length=2000)
    messages: list[ReportedMessage] = Field(default_factory=list, max_length=50)


@contextmanager
def _refusals() -> Iterator[None]:
    try:
        yield
    except service.Rejected as exc:
        raise exc.http() from exc
    except LookupError as exc:
        raise NotFound(str(exc)) from exc


@router.get("/config")
def config(p: Human) -> dict[str, Any]:
    """What this server accepts, so clients offer the post-quantum suite only when it is switched on."""
    return {"suites": list(service.enabled_suites()), "default_suite": service.DEFAULT_SUITE,
            "pq_enabled": service.pq_enabled(), "retention_days": service.retention_days(),
            "max_devices": service.MAX_DEVICES, "min_expiry_seconds": 60, "message_format": envelope.FORMAT,
            "max_group_members": service.MAX_GROUP_MEMBERS, "recovery_wait_hours": service.recovery_wait_hours(),
            "max_device_name": service.MAX_DEVICE_NAME, "max_body_bytes": envelope.MAX_BODY_BYTES,
            "neutral_user_id": pgpkeys.NEUTRAL_USER_ID}


# ---------------------------------------------------------------- my devices
@router.post("/devices/challenge")
def challenge(body: ChallengeIn, p: Human, db: DB) -> dict[str, Any]:
    """A one-time number to sign, which proves that this device holds its key. Adding a device needs a fresh sign-in."""
    if body.purpose != "approve":
        require_recent_auth(p, "add a device for secure messages")
    with _refusals():
        row = service.new_challenge(db, p.user_id, body.purpose)
    return {"challenge_id": row.id, "nonce": row.nonce, "expires_at": row.expires_at.isoformat()}


@router.post("/devices")
def register_device(body: DeviceIn, p: Human, db: DB) -> dict[str, Any]:
    with _refusals():
        dev, restored = service.register_device(db, p.user_id, body.suite, body.bundle, body.openpgp_key,
                                                challenge_id=body.challenge_id, proof=body.proof, name=body.name)
        return service.own_view(dev, restored)


@router.get("/devices/me")
def my_devices(p: Human, db: DB) -> dict[str, Any]:
    return {"devices": [service.own_view(d) for d in service.live_devices(db, p.user_id, ("active", "pending"))]}


@router.post("/devices/approve")
def approve_device(body: ApproveIn, p: Human, db: DB) -> dict[str, Any]:
    with _refusals():
        return service.own_view(service.approve(db, p.user_id, body.device_id, body.approver_device_id,
                                                body.challenge_id, body.proof))


@router.post("/devices/recover")
def recover(body: RecoverIn, p: Human, db: DB) -> dict[str, Any]:
    with _refusals():
        return service.own_view(service.start_recovery(db, p.user_id, body.device_id, body.challenge_id, body.proof))


@router.post("/devices/recover/finish")
def finish_recovery(body: DeviceRef, p: Human, db: DB) -> dict[str, Any]:
    with _refusals():
        return service.own_view(service.finish_recovery(db, p.user_id, body.device_id))


@router.put("/devices/{device_id}/name")
def rename_device(device_id: PathId, body: NameIn, p: Human, db: DB) -> dict[str, Any]:
    with _refusals():
        return service.own_view(service.rename(db, p.user_id, device_id, body.name))


@router.put("/devices/{device_id}/key")
def renew_key(device_id: PathId, body: KeyIn, p: Human, db: DB) -> dict[str, Any]:
    with _refusals():
        return service.own_view(service.renew_key(db, p.user_id, device_id, body.openpgp_key))


@router.put("/devices/{device_id}/prekey")
def rotate_prekey(device_id: PathId, body: BundleIn, p: Human, db: DB) -> dict[str, Any]:
    with _refusals():
        return service.own_view(service.rotate_prekey(db, p.user_id, device_id, body.bundle))


@router.delete("/devices/{device_id}")
def revoke_device(device_id: PathId, p: Human, db: DB) -> dict[str, Any]:
    with _refusals():
        service.revoke_device(db, p.user_id, device_id)
    return {"revoked": device_id}


# ---------------------------------------------------------------- other people's keys
@router.post("/bundles/query")
def query_bundles(body: BundlesQuery, p: Human, db: DB) -> dict[str, Any]:
    return service.bundles_for(db, p.user_id, body.user_ids, body.conv)


@router.post("/history/query")
def query_history(body: HistoryQuery, p: Human, db: DB) -> dict[str, Any]:
    return {"entries": service.history_for(db, p.user_id, body.user_id, body.conv, body.after_seq)}


@router.post("/contacts/query")
def query_contacts(body: ContactsQuery, p: Human, db: DB) -> dict[str, Any]:
    return service.contacts(db, p.user_id, body.q)


# ---------------------------------------------------------------- conversations
@router.post("/conversations/new-id")
def new_conversation_id(p: Human) -> dict[str, Any]:
    return {"conv_id": service.new_conv_id()}


@router.get("/groups")
def my_groups(p: Human, db: DB) -> dict[str, Any]:
    return {"groups": groups.mine(db, p.user_id)}


@router.post("/groups")
def create_group(body: GroupIn, p: Human, db: DB) -> dict[str, Any]:
    with _refusals():
        return groups.create(db, p.user_id, body.user_ids)


@router.post("/groups/accept")
def accept_group(body: ConvRef, p: Human, db: DB) -> dict[str, Any]:
    with _refusals():
        return groups.accept(db, body.conv, p.user_id)


@router.post("/groups/decline")
def decline_group(body: ConvRef, p: Human, db: DB) -> dict[str, Any]:
    with _refusals():
        return groups.decline(db, body.conv, p.user_id)


@router.post("/groups/leave")
def leave_group(body: ConvRef, p: Human, db: DB) -> dict[str, Any]:
    with _refusals():
        groups.leave(db, body.conv, p.user_id)
    return {"conv": body.conv, "left": True}


@router.post("/groups/invite")
def invite_to_group(body: GroupMemberRef, p: Human, db: DB) -> dict[str, Any]:
    with _refusals():
        return groups.invite(db, body.conv, p.user_id, body.user_id)


@router.post("/groups/remove")
def remove_from_group(body: GroupMemberRef, p: Human, db: DB) -> dict[str, Any]:
    with _refusals():
        return groups.remove(db, body.conv, p.user_id, body.user_id)


# ---------------------------------------------------------------- messages
@router.post("/messages")
def send_message(body: MessageIn, p: Human, db: DB) -> dict[str, Any]:
    with _refusals():
        return service.send(db, p.user_id, body.mode, body.header, body.nonce, body.ciphertext,
                            [d.model_dump() for d in body.deliveries], body.expires_in_seconds,
                            sender_device_id=body.sender_device_id)


@router.post("/inbox/fetch")
def fetch_inbox(body: FetchIn, p: Human, db: DB) -> dict[str, Any]:
    with _refusals():
        return service.inbox(db, p.user_id, body.device_id, body.limit, body.after)


@router.post("/inbox/ack")
def ack_inbox(body: AckIn, p: Human, db: DB) -> dict[str, Any]:
    with _refusals():
        return {"deleted": service.ack(db, p.user_id, body.device_id, body.delivery_ids)}


@router.post("/reports")
def report(body: ReportIn, p: Human, db: DB) -> dict[str, Any]:
    with _refusals():
        return {"report_id": service.report(db, p.user_id, body.user_id, body.reason, body.note,
                                            [m.model_dump() for m in body.messages])}
