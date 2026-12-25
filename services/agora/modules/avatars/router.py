from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, get_principal, require_member_human
from agora.core.db import get_db
from agora.core.errors import BadRequest, NotFound
from agora.modules.staffaudit import api as staffaudit

from . import catalogue, service

router = APIRouter(prefix="/avatars", tags=["avatars"])


def limit(db: Session, user_id: str, action: str, n: int, per_seconds: int) -> None:
    try:
        from agora.modules.moderation.api import allow_action
    except ImportError:
        return
    if not allow_action(db, user_id, action, n, per_seconds):
        raise BadRequest("slow down: too many changes in a short time, try again later")


def check_known(user_id: str, data: bytes) -> None:
    """The known-image check (off unless the operator turns it on). Blocking: run it in a worker thread."""
    try:
        from agora.modules.moderation import api as moderation
    except ImportError:
        return
    moderation.check_image(user_id, data, "avatar")


_IMAGE_HEADERS = {"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'"}


def _image(db: Session, owner_id: str, data: bytes, if_none_match: str | None = None) -> Response:
    """`data` was read through the visibility check, so a 304 is only ever sent to a viewer still allowed to see it."""
    headers = {**_IMAGE_HEADERS, "Cache-Control": service.cache_control(db, owner_id)}
    if headers["Cache-Control"].endswith("no-store"):
        headers["Pragma"] = "no-cache"
        return Response(data, media_type="image/webp", headers=headers)
    headers["ETag"] = service.etag(db, owner_id)
    if if_none_match and if_none_match == headers["ETag"]:
        return Response(status_code=304, headers=headers)
    return Response(data, media_type="image/webp", headers=headers)


class BuilderIn(BaseModel):
    spec: dict[str, str] = Field(default_factory=dict)
    use: bool = True


class ModeIn(BaseModel):
    mode: Literal["builder", "photo"]


class VisibilityIn(BaseModel):
    photo_visibility: Literal["public", "followers", "matches", "private"]


class ReasonIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


@router.get("/catalogue")
def get_catalogue(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    return catalogue.view(service.rank_step(db, p.user_id))


@router.get("/me")
def me(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.own_view(db, p.user_id)


@router.put("/me/builder")
def put_builder(body: BuilderIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict[str, Any]:
    limit(db, p.user_id, "avatars.save", 120, 3600)
    return service.set_builder(db, p.user_id, body.spec, body.use)


@router.put("/me/mode")
def put_mode(body: ModeIn, p: Principal = Depends(require_member_human), db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.set_mode(db, p.user_id, body.mode)


@router.post("/me/photo")
async def upload_photo(file: UploadFile = File(...), p: Principal = Depends(require_member_human),
                       db: Session = Depends(get_db)) -> dict[str, Any]:
    limit(db, p.user_id, "avatars.photo", 20, 3600)
    data = await file.read(service.MAX_BYTES + 1)
    # Audit P2-6 / review M5: decoding is CPU-heavy, so it runs on the avatars' own small executor (never on the event
    # loop, never on the worker threads every other route shares); when that is full the upload is refused at once.
    try:
        clean = await service.clean_picture_async(data)
    except service.DecodeBusy:
        raise HTTPException(status_code=503, detail="Agora is busy processing pictures; try again in a minute",
                            headers={"Retry-After": str(service.RETRY_AFTER)}) from None
    await run_in_threadpool(check_known, p.user_id, data)  # the bytes as uploaded, before anything is stored
    return service.store_photo(db, p.user_id, clean)


@router.get("/me/photo")
def my_photo(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> Response:
    return _image(db, p.user_id, service.photo_bytes(db, p.user_id, p.user_id))


@router.get("/me/photo-visibility")
def get_photo_visibility(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    """Who sees my uploaded picture (audit P2-7): {photo_visibility, levels, default}."""
    return service.visibility_view(db, p.user_id)


@router.put("/me/photo-visibility")
def put_photo_visibility(body: VisibilityIn, p: Principal = Depends(require_member_human),
                         db: Session = Depends(get_db)) -> dict[str, Any]:
    limit(db, p.user_id, "avatars.save", 120, 3600)
    return service.set_photo_visibility(db, p.user_id, body.photo_visibility)


@router.delete("/me/photo")
def delete_photo(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    return service.delete_photo(db, p.user_id)


@router.get("/batch")
def batch(ids: str = Query(default="", max_length=6500), p: Principal = Depends(get_principal),
          db: Session = Depends(get_db)) -> dict[str, Any]:
    """Avatars for up to 100 members at once (comma-separated ids), for lists that show names."""
    wanted = [i.strip() for i in ids.split(",") if i.strip()][:100]
    return {"items": service.many(db, wanted, p.user_id)}


@router.get("/user/{user_id}")
def user_avatar(user_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> dict[str, Any]:
    out = service.public_view(db, user_id, p.user_id)
    if out is None:
        raise NotFound("member not found")
    return out


@router.get("/user/{user_id}/photo")
def user_photo(user_id: str, p: Principal = Depends(get_principal), db: Session = Depends(get_db),
               if_none_match: str | None = Header(default=None, max_length=100)) -> Response:
    return _image(db, user_id, service.photo_bytes(db, user_id, p.user_id), if_none_match)


@router.post("/staff/{user_id}/remove-photo")
def staff_remove(user_id: str, body: ReasonIn, p: Principal = Depends(staffaudit.staff_human),
                 db: Session = Depends(get_db)) -> dict[str, Any]:
    from agora.modules.staffaudit import api as audit

    out = service.staff_remove_photo(db, user_id, body.reason)
    audit.record(db, p, "avatars.remove_photo", [user_id], ("avatar", user_id), body.reason)
    return out
