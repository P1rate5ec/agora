from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_human, require_recent_auth
from agora.core.db import get_db
from agora.core.savedroute import SavedRoute
from agora.fieldlimits import CODE, ID
from agora.modules.staffaudit import api as staffaudit

from . import agora_key, crypto, installs, keys, revocations, views
from . import service as svc

router = APIRouter(prefix="/signedskills", tags=["signedskills"], route_class=SavedRoute)  # saves before it answers
Text2000 = Field(default="", max_length=2000)


class KeyIn(BaseModel):
    public_key: str = Field(max_length=128)
    proof: str = Field(max_length=256)  # signature by this key over crypto.key_proof_message


class KeyRetireIn(BaseModel):
    compromised: bool = False
    key_id: str | None = Field(None, max_length=CODE)  # an earlier key; empty = the current one


class SkillFields(BaseModel):
    name: str = Field(max_length=120)
    description: str = Text2000
    changes: str = Field(default="", max_length=1000)
    instructions: str = Field(max_length=20000)
    tools: list[dict[str, Any]] = Field(default_factory=list, max_length=20)
    tests: list[dict[str, Any]] = Field(max_length=20)


class SkillIn(SkillFields):
    skill_id: str | None = Field(None, max_length=ID)


class SigIn(BaseModel):
    signature: str = Field(max_length=256)


class TestIn(BaseModel):
    __test__ = False
    consent: bool = False  # an unpublished draft may go to an AI provider that may keep it for a while


class RevokeIn(BaseModel):
    reason: str = Field(default="", max_length=1000)


class InstallIn(BaseModel):
    target_kind: Literal["group", "agent", "personal"]
    target_id: str = Field(max_length=ID)


# ---- keys -------------------------------------------------------------------------------------------------------------
@router.put("/keys/me")
def put_key(body: KeyIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    if any(k.public_key != body.public_key for k in keys.history(db, p.user_id)):
        require_recent_auth(p, "change your signing key")
    row, replaced = keys.register(db, p.user_id, body.public_key, body.proof)
    return {**keys.view(row), "replaced": replaced}


@router.get("/keys/me")
def my_key(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    rows = keys.history(db, p.user_id)
    cur = next((k for k in rows if k.retired_at is None), None)
    return {"user_id": p.user_id, "public_key": cur.public_key if cur else None, "key_id": crypto.key_id(cur.public_key) if cur else None,
            "history": [keys.view(k) for k in rows], "expert": svc.expert_evidence(db, p.user_id)}


@router.post("/keys/me/retire")
def retire_key(body: KeyRetireIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    """Stop using a key. Reporting it stolen also withdraws every skill it signed."""
    if body.key_id:
        if not body.compromised:
            cur = keys.current(db, p.user_id)
            if cur is None or crypto.key_id(cur.public_key) != body.key_id:
                return {"key": None, "withdrawn": 0}
            k = keys.retire(db, p.user_id, False)
        else:
            k = keys.mark_compromised(db, p.user_id, body.key_id)
    else:
        k = keys.retire(db, p.user_id, body.compromised)
    return {"key": keys.view(k), "withdrawn": revocations.withdraw_signed_with(db, k) if body.compromised else 0}


@router.get("/agora-key")
def agora_public_key(p: Principal = Depends(get_principal)) -> dict:
    return agora_key.info()


@router.get("/key-health")
def key_health(p: Principal = Depends(staffaudit.admin_human), db: Session = Depends(get_db)) -> dict:
    return agora_key.health(db)


# ---- skills -----------------------------------------------------------------------------------------------------------
@router.post("/skills", status_code=201)
def create(body: SkillIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    v = svc.create_version(db, p.user_id, body.model_dump(exclude={"skill_id"}), body.skill_id)
    return views.full(db, v, p.user_id)


@router.get("/skills")
def directory(q: str | None = Query(None, max_length=200), limit: int = Query(50, ge=1, le=50), offset: int = Query(0, ge=0, le=5000),
              p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return views.search(db, p.user_id, q, limit, offset)


@router.get("/skills/mine")
def mine(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return views.mine(db, p.user_id)


@router.get("/versions/{version_id}")
def get_version(version_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return views.full(db, svc.visible_version(db, p.user_id, version_id), p.user_id)


@router.put("/versions/{version_id}")
def edit_draft(version_id: str, body: SkillFields, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return views.full(db, svc.update_draft(db, p.user_id, version_id, body.model_dump()), p.user_id)


@router.delete("/versions/{version_id}", status_code=204)
def delete_draft(version_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> None:
    svc.delete_draft(db, p.user_id, version_id)


@router.post("/versions/{version_id}/sign")
def sign(version_id: str, body: SigIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return views.full(db, svc.author_sign(db, p.user_id, version_id, body.signature), p.user_id)


@router.post("/versions/{version_id}/test")
def test(version_id: str, body: TestIn | None = None, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    """Runs for about 20 seconds at most; `tests.complete` false means: call again to go on."""
    return views.full(db, svc.run_tests(db, p.user_id, version_id, bool(body and body.consent)), p.user_id)


@router.post("/versions/{version_id}/publish")
def publish(version_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return views.full(db, svc.publish(db, p.user_id, version_id), p.user_id)


@router.post("/versions/{version_id}/endorse")
def endorse(version_id: str, body: SigIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return views.full(db, svc.endorse(db, p.user_id, version_id, body.signature), p.user_id)


@router.delete("/versions/{version_id}/endorse", status_code=204)
def withdraw_endorsement(version_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> None:
    svc.withdraw_endorsement(db, p.user_id, version_id)


@router.post("/versions/{version_id}/revoke")
def revoke(version_id: str, body: RevokeIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    v = revocations.revoke(db, p.user_id, p.is_admin, version_id, body.reason)
    author = svc.skill_of(db, v).author_id
    if author != p.user_id:  # only an admin gets here for someone else's skill
        staffaudit.record(db, p, "signedskills.revoke", [author], ("signedskills_version", version_id), body.reason)
    return views.views(db, [v], p.user_id)[0]


@router.get("/revocations")
def revoked(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return revocations.listing(db)


@router.get("/revocations/signed")
def revoked_signed(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict:
    return revocations.signed_list(db)


# ---- installs --------------------------------------------------------------------------------------------------------
@router.get("/targets")
def targets(p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> list[dict]:
    return installs.targets(db, p.user_id)


@router.post("/versions/{version_id}/install", status_code=201)
def install(version_id: str, body: InstallIn, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return installs.install(db, p.user_id, version_id, body.target_kind, body.target_id)


@router.get("/installs")
def list_installs(target_kind: Literal["group", "agent", "personal"] | None = None, target_id: str | None = Query(None, max_length=ID),
                  p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> list[dict]:
    return installs.overview(db, p.user_id, target_kind, target_id)


@router.post("/installs/{install_id}/update")
def update_install(install_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> dict:
    return installs.update(db, p.user_id, install_id)


@router.delete("/installs/{install_id}", status_code=204)
def uninstall(install_id: str, p: Principal = Depends(require_human), db: Session = Depends(get_db)) -> None:
    installs.uninstall(db, p.user_id, install_id)
