"""Workspace storage routes (included by router.py). Behind `AGORA_FLAG_WORKSPACE_STORAGE=1` (OFF by default).

Members get presigned URLs, so file bytes go between the browser and the storage server, never through this API. A
link works for whoever has it until it expires, so links last minutes, not hours.
Member files live under `files/`; other prefixes are reserved for Agora features (e.g. `houseexam/`, encrypted).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from agora.core.auth import Principal, require_human
from agora.core.db import get_db
from agora.core.errors import BadRequest, Conflict, NotFound

from .access import member_ws, outside_services, storage_on
from .storage import AlreadyThere, NotFoundInStorage, QuotaExceeded, StorageError, check_key, get_storage

router = APIRouter(dependencies=[Depends(storage_on)])
USER_PREFIX = "files/"
LINK_SECONDS, LINK_MAX = 300, 900


def _key(key: str) -> str:
    try:
        return USER_PREFIX + check_key(key.removeprefix(USER_PREFIX))
    except StorageError as exc:
        raise BadRequest(str(exc)) from None


class UploadIn(BaseModel):
    key: str = Field(max_length=500)
    size: int = Field(ge=0)
    expires: int = Field(default=LINK_SECONDS, ge=60, description=f"seconds; at most {LINK_MAX} are given")
    overwrite: bool = Field(True, description="false: answer 409 when a file with this name exists")


class DownloadIn(BaseModel):
    key: str = Field(max_length=500)
    expires: int = Field(default=LINK_SECONDS, ge=60, description=f"seconds; at most {LINK_MAX} are given")


@router.get("/{workspace_id}/storage")
def storage_usage(workspace_id: str, db: Session = Depends(get_db), p: Principal = Depends(require_human)):
    ws = member_ws(db, workspace_id, p.user_id, live=True)
    with outside_services():
        st = get_storage()
        return {**st.usage(ws.id).as_dict(), "backend": st.kind,
                "note": "Agora's backend holds this storage's credentials: it is not covered by the encrypted volume."}


@router.get("/{workspace_id}/storage/objects")
def list_objects(workspace_id: str, prefix: str = Query("", max_length=500), limit: int = Query(200, ge=1, le=1000),
                 cursor: str = Query("", max_length=512), db: Session = Depends(get_db),
                 p: Principal = Depends(require_human)):
    ws = member_ws(db, workspace_id, p.user_id, live=True)
    after = USER_PREFIX + cursor if cursor else ""
    with outside_services():
        items, more = get_storage().page(ws.id, USER_PREFIX + prefix.removeprefix(USER_PREFIX), limit, after)
    return {"objects": [{"key": o["key"].removeprefix(USER_PREFIX), "size": o["size"]} for o in items],
            "next_cursor": more.removeprefix(USER_PREFIX) if more else None}


@router.post("/{workspace_id}/storage/upload-url")
def upload_url(workspace_id: str, body: UploadIn, db: Session = Depends(get_db), p: Principal = Depends(require_human)):
    ws = member_ws(db, workspace_id, p.user_id, live=True)
    key, seconds = _key(body.key), min(body.expires, LINK_MAX)
    with outside_services():
        try:
            url = get_storage().presign_put(ws.id, key, body.size, seconds, overwrite=body.overwrite)
        except QuotaExceeded:
            return JSONResponse({"detail": "not enough free space in the shared storage"}, status_code=413)
        except AlreadyThere as exc:
            raise Conflict(str(exc)) from None
    return {"url": url, "method": "PUT", "headers": {"Content-Length": str(body.size)}, "expires_in": seconds}


@router.post("/{workspace_id}/storage/download-url")
def download_url(workspace_id: str, body: DownloadIn, db: Session = Depends(get_db),
                 p: Principal = Depends(require_human)):
    ws = member_ws(db, workspace_id, p.user_id, live=True)
    key, seconds = _key(body.key), min(body.expires, LINK_MAX)
    with outside_services():
        try:
            return {"url": get_storage().presign_get(ws.id, key, seconds), "expires_in": seconds}
        except NotFoundInStorage:
            raise NotFound("object not found") from None


@router.delete("/{workspace_id}/storage/objects")
def delete_object(workspace_id: str, key: str = Query(max_length=512), db: Session = Depends(get_db),
                  p: Principal = Depends(require_human)):
    ws = member_ws(db, workspace_id, p.user_id, admin=True, live=True)
    with outside_services():
        get_storage().delete(ws.id, _key(key))
    return {"deleted": key}
