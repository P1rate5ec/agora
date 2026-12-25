"""If We Vanish routes (flag AGORA_FLAG_IFWEVANISH, off by default: release triggers need legal review)."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, require_adult_human, require_human
from agora.core.db import get_db
from agora.fieldlimits import BLOB, CODE, HASH, ID, LINE, Id

from . import material, people, release, service, views
from .common import enabled
from .material import Protection, Share


def _enabled() -> None:
    if not enabled():
        raise HTTPException(status_code=404, detail="Not Found")


router = APIRouter(prefix="/ifwevanish", tags=["ifwevanish"], dependencies=[Depends(_enabled)])
Adult = Annotated[Principal, Depends(require_adult_human)]  # deposits are legal arrangements: 18+
# People only. A sign of life sent by an AI agent proves nothing: it would go on checking in for an empty group.
Human = Annotated[Principal, Depends(require_human)]
DB = Annotated[Session, Depends(get_db)]


class ShareIn(BaseModel):
    user_id: str = Field(max_length=ID)
    envelope: dict
    fingerprint: str = Field(max_length=HASH)


class ProtectionIn(BaseModel):
    """Either `shares` + `share_ref` (the key was split in the browser) or `key_b64` (Agora holds the key)."""

    key_b64: str | None = Field(None, max_length=BLOB)
    shares: list[ShareIn] = Field(default_factory=list, max_length=material.MAX_AGENTS)
    share_ref: str = Field("", max_length=CODE)
    owner_envelope: dict | None = None

    def protection(self) -> Protection:
        return Protection(self.key_b64, [Share(s.user_id, s.envelope, s.fingerprint) for s in self.shares],
                          self.share_ref, self.owner_envelope)


class BeneficiaryIn(BaseModel):
    user_id: str = Field(max_length=ID)
    licence_ref: str = Field("", max_length=200)
    active_until: datetime | None = None


class MaterialIn(ProtectionIn):
    artifact_sha256: str = Field(max_length=HASH)
    ciphertext_b64: str | None = Field(None, max_length=BLOB)
    ciphertext_location: dict = Field(default_factory=dict)
    release_agents: list[Id] = Field(min_length=2, max_length=material.MAX_AGENTS)
    k: int = 2


class DepositIn(MaterialIn):
    title: str = Field(min_length=1, max_length=200)
    group_id: str | None = Field(None, max_length=ID)
    arbiter_id: str | None = Field(None, max_length=ID)
    heartbeat_days: int = 30
    challenge_days: int = 14
    beneficiaries: list[BeneficiaryIn] = Field(default_factory=list, max_length=service.MAX_RECIPIENTS)
    client_ref: str | None = Field(None, min_length=8, max_length=CODE)


class VersionIn(MaterialIn):
    note: str = Field("", max_length=500)


class AgentsIn(ProtectionIn):
    release_agents: list[Id] = Field(min_length=2, max_length=material.MAX_AGENTS)
    k: int = 2


class SettingsIn(BaseModel):
    title: str | None = Field(None, max_length=200)
    heartbeat_days: int | None = None
    challenge_days: int | None = None
    arbiter_id: str | None = Field(None, max_length=ID)


class HeartbeatIn(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a new version has its own route; it must never be dropped silently

    note: str = Field("", max_length=LINE)


class EvidenceIn(BaseModel):
    evidence: str = Field(min_length=1, max_length=2000)


class AnswerIn(BaseModel):
    answer: str = Field(min_length=1, max_length=2000)


class ApproveIn(BaseModel):
    """`shares`: my key piece wrapped again to each recipient (`user_id` is the recipient). Split keys only."""

    shares: list[ShareIn] = Field(default_factory=list, max_length=service.MAX_RECIPIENTS)


class LeaveIn(BaseModel):
    role: Literal["agent", "arbiter", "beneficiary"]


def _view(db: Session, deposit_id: str, p: Principal) -> dict:
    return views.to_dict(db, views.require_seen(db, deposit_id, p.user_id), p.user_id)


@router.post("/deposits")
def create(body: DepositIn, p: Adult, db: DB) -> dict:
    d = service.create_deposit(
        db, p.user_id, body.title, body.artifact_sha256, body.protection(), list(body.release_agents), body.k,
        ciphertext_location=body.ciphertext_location, ciphertext_b64=body.ciphertext_b64, group_id=body.group_id,
        arbiter_id=body.arbiter_id, heartbeat_days=body.heartbeat_days, challenge_days=body.challenge_days,
        recipients=[b.model_dump() for b in body.beneficiaries], client_ref=body.client_ref)
    return views.to_dict(db, d, p.user_id)


@router.get("/deposits")
def list_mine(p: Human, db: DB, offset: int = Query(0, ge=0, le=100_000), limit: int = Query(30, ge=1, le=100)) -> dict:
    return views.list_for(db, p.user_id, offset, limit)


@router.get("/people")
def people_to_name(p: Adult, db: DB, group_id: str | None = Query(None, max_length=ID)) -> dict:
    """Connections who may be named on a deposit (for a group: people outside it)."""
    return {"items": people.nameable(db, p.user_id, group_id)}


@router.get("/people/keys")
def people_keys(p: Adult, db: DB, user_ids: str = Query(min_length=1, max_length=2000)) -> list[dict]:
    """Which vault keys do these people (comma separated, 20 at most) have? One answer for every reason not to say."""
    return people.keys_for(db, p.user_id, [u for u in user_ids.split(",") if u][:20])


@router.get("/deposits/{deposit_id}")
def get(deposit_id: str, p: Human, db: DB) -> dict:
    return _view(db, deposit_id, p)


@router.patch("/deposits/{deposit_id}")
def settings(deposit_id: str, body: SettingsIn, p: Adult, db: DB) -> dict:
    d = service.update_settings(db, deposit_id, p.user_id, body.title, body.heartbeat_days, body.challenge_days,
                                body.arbiter_id)
    return views.to_dict(db, d, p.user_id)


@router.get("/deposits/{deposit_id}/versions")
def versions(deposit_id: str, p: Human, db: DB) -> list[dict]:
    return views.versions(db, views.require_seen(db, deposit_id, p.user_id))


@router.post("/deposits/{deposit_id}/versions")
def new_version(deposit_id: str, body: VersionIn, p: Adult, db: DB) -> dict:
    d = service.new_version(db, deposit_id, p.user_id, body.artifact_sha256, body.protection(),
                            list(body.release_agents), body.k, body.ciphertext_location, body.ciphertext_b64, body.note)
    return views.to_dict(db, d, p.user_id)


@router.put("/deposits/{deposit_id}/agents")
def set_agents(deposit_id: str, body: AgentsIn, p: Adult, db: DB) -> dict:
    prot = body.protection() if body.shares or body.key_b64 else None
    return views.to_dict(db, service.set_agents(db, deposit_id, p.user_id, list(body.release_agents), body.k, prot),
                         p.user_id)


@router.get("/deposits/{deposit_id}/owner-key")
def owner_key(deposit_id: str, p: Adult, db: DB) -> dict:
    return release.owner_key(db, deposit_id, p.user_id)


@router.post("/deposits/{deposit_id}/beneficiaries")
def add_beneficiary(deposit_id: str, body: BeneficiaryIn, p: Adult, db: DB) -> dict:
    service.add_beneficiary(db, deposit_id, p.user_id, body.user_id, body.licence_ref, body.active_until)
    return _view(db, deposit_id, p)


@router.delete("/deposits/{deposit_id}/beneficiaries/{user_id}")
def end_licence(deposit_id: str, user_id: str, p: Adult, db: DB) -> dict:
    return views.to_dict(db, service.end_licence(db, deposit_id, p.user_id, user_id), p.user_id)


@router.post("/deposits/{deposit_id}/heartbeat")
def heartbeat(deposit_id: str, body: HeartbeatIn, p: Human, db: DB) -> dict:
    """"We are still here". Open to every human in the group, whatever their age check says: a sign of life must
    never be refused for a reason that has nothing to do with being alive."""
    return views.to_dict(db, service.heartbeat(db, deposit_id, p.user_id, body.note), p.user_id)


@router.post("/deposits/{deposit_id}/cancel")
def cancel(deposit_id: str, p: Adult, db: DB) -> dict:
    return views.to_dict(db, service.request_cancel(db, deposit_id, p.user_id), p.user_id)


@router.post("/deposits/{deposit_id}/cancel/stop")
def stop_cancel(deposit_id: str, p: Adult, db: DB) -> dict:
    return views.to_dict(db, service.undo_cancel(db, deposit_id, p.user_id), p.user_id)


@router.post("/deposits/{deposit_id}/accept")
def accept(deposit_id: str, p: Adult, db: DB) -> dict:
    return views.to_dict(db, service.accept_role(db, deposit_id, p.user_id), p.user_id)


@router.post("/deposits/{deposit_id}/leave")
def leave(deposit_id: str, body: LeaveIn, p: Human, db: DB) -> dict:
    service.leave(db, deposit_id, p.user_id, body.role)
    return {"left": True}


@router.post("/deposits/{deposit_id}/dissolution")
def dissolution(deposit_id: str, body: EvidenceIn, p: Adult, db: DB) -> dict:
    return views.to_dict(db, release.declare_dissolution(db, deposit_id, p.user_id, body.evidence), p.user_id)


@router.post("/deposits/{deposit_id}/breach")
def breach(deposit_id: str, body: EvidenceIn, p: Adult, db: DB) -> dict:
    return views.to_dict(db, release.declare_breach(db, deposit_id, p.user_id, body.evidence), p.user_id)


@router.post("/deposits/{deposit_id}/breach/answer")
def answer_breach(deposit_id: str, body: AnswerIn, p: Adult, db: DB) -> dict:
    return views.to_dict(db, release.answer_breach(db, deposit_id, p.user_id, body.answer), p.user_id)


@router.post("/deposits/{deposit_id}/breach/withdraw")
def withdraw_breach(deposit_id: str, p: Adult, db: DB) -> dict:
    return views.to_dict(db, release.withdraw_breach(db, deposit_id, p.user_id), p.user_id)


@router.get("/deposits/{deposit_id}/my-share")
def my_share(deposit_id: str, p: Adult, db: DB) -> dict:
    return release.my_share(db, deposit_id, p.user_id)


@router.post("/deposits/{deposit_id}/approve-release")
def approve(deposit_id: str, p: Adult, db: DB, body: ApproveIn | None = None) -> dict:
    shares = [Share(s.user_id, s.envelope, s.fingerprint) for s in (body.shares if body else [])]
    return views.to_dict(db, release.approve_release(db, deposit_id, p.user_id, shares), p.user_id)


@router.post("/deposits/{deposit_id}/approve-release/withdraw")
def withdraw_approval(deposit_id: str, p: Adult, db: DB) -> dict:
    return views.to_dict(db, release.withdraw_approval(db, deposit_id, p.user_id), p.user_id)


@router.get("/deposits/{deposit_id}/key")
def key(deposit_id: str, p: Adult, db: DB) -> dict:
    return release.key_for(db, deposit_id, p.user_id)


@router.get("/deposits/{deposit_id}/copy")
def copy(deposit_id: str, p: Adult, db: DB) -> dict:
    """The encrypted copy, when Agora keeps it: recipients only, after the release."""
    return release.copy_for(db, deposit_id, p.user_id)
