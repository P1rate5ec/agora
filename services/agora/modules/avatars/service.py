"""Avatar logic: builder parts, uploaded pictures (metadata stripped), who may see a picture, export and erasure.

Privacy: an uploaded picture of a younger member (13-17) is shown only to viewers the rule for younger members allows
(`moderation.api.teen_pair_allowed`); everyone else sees their builder avatar. Blocked pairs see nothing. Pictures
are re-encoded from pixels only, so EXIF/GPS, camera serials and every other piece of metadata are gone, and they are
never sent to an AI model.
"""
from __future__ import annotations

import io
import warnings
from typing import Any

from PIL import Image, ImageOps
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, NotFound
from agora.core.models import User

from . import catalogue
from .models import AvatarsAvatar

MAX_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 40_000_000
SIZE = 512
FORMATS = {"JPEG", "PNG", "WEBP", "GIF"}


def _row(db: Session, user_id: str, create: bool = False) -> AvatarsAvatar | None:
    row = db.execute(select(AvatarsAvatar).where(AvatarsAvatar.user_id == user_id)).scalar_one_or_none()
    if row is None and create:
        row = AvatarsAvatar(user_id=user_id, mode="builder", spec=catalogue.seeded_default(user_id))
        db.add(row)
        db.flush()
    return row


def rank_step(db: Session, user_id: str) -> int:
    """The member's rank step (1-25) for builder unlocks; 1 if reputation is missing."""
    try:
        from agora.modules.reputation import api as reputation_api

        return int(reputation_api.rank(db, user_id)["step"])
    except Exception:  # noqa: BLE001 - reputation missing or off: nothing beyond step 1 unlocks
        return 1


def own_view(db: Session, user_id: str) -> dict[str, Any]:
    row = _row(db, user_id)
    has_photo = bool(row and row.photo and not row.photo_removed)
    return {"user_id": user_id, "mode": row.mode if row else "builder",
            "spec": catalogue.clean(row.spec if row else None, user_id), "has_photo": has_photo,
            "photo_url": _photo_url(row) if has_photo and row else None,
            "photo_removed_reason": row.photo_removed_reason if row and row.photo_removed and not row.photo else None,
            "step": rank_step(db, user_id)}


def _photo_url(row: AvatarsAvatar) -> str:
    return f"/v1/avatars/user/{row.user_id}/photo?v={row.photo_version}"


def set_builder(db: Session, user_id: str, spec: dict[str, Any], use: bool = True) -> dict[str, Any]:
    row = _row(db, user_id, create=True)
    assert row is not None
    row.spec = catalogue.validate(spec, rank_step(db, user_id), catalogue.clean(row.spec, user_id))
    if use:
        row.mode = "builder"
    db.flush()
    return own_view(db, user_id)


def set_mode(db: Session, user_id: str, mode: str) -> dict[str, Any]:
    row = _row(db, user_id, create=True)
    assert row is not None
    if mode == "photo" and not (row.photo and not row.photo_removed):
        raise BadRequest("upload a picture first")
    row.mode = mode
    db.flush()
    return own_view(db, user_id)


def clean_picture(data: bytes) -> bytes:
    """A square 512x512 WebP rebuilt from pixels only. The type comes from the content, never the file name."""
    if not data:
        raise BadRequest("the file is empty")
    if len(data) > MAX_BYTES:
        raise BadRequest("pictures can be at most 8 MB")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            img = Image.open(io.BytesIO(data))
            if (img.format or "") not in FORMATS:
                raise BadRequest("use a JPEG, PNG, WebP or GIF picture")
            if img.width * img.height > MAX_PIXELS:
                raise BadRequest("that picture is too large")
            img.seek(0)  # an animated GIF keeps its first frame only
            img.load()
    except BadRequest:
        raise
    except Exception as exc:
        raise BadRequest("that file is not a picture Agora can read") from exc
    img = ImageOps.exif_transpose(img).convert("RGBA")  # upright, then the EXIF that said how is dropped
    img = ImageOps.fit(img, (SIZE, SIZE), method=Image.Resampling.LANCZOS)
    pixels = Image.frombytes(img.mode, img.size, img.tobytes())  # nothing from img.info can ride along
    out = io.BytesIO()
    pixels.save(out, "WEBP", quality=88)
    return out.getvalue()


def upload_photo(db: Session, user_id: str, data: bytes) -> dict[str, Any]:
    clean = clean_picture(data)
    row = _row(db, user_id, create=True)
    assert row is not None
    row.photo, row.photo_removed, row.photo_removed_reason = clean, False, ""
    row.photo_version += 1
    row.mode = "photo"
    db.flush()
    return own_view(db, user_id)


def delete_photo(db: Session, user_id: str) -> dict[str, Any]:
    row = _row(db, user_id)
    if row is not None:
        row.photo, row.mode = None, "builder"
        row.photo_version += 1
        db.flush()
    return own_view(db, user_id)


def staff_remove_photo(db: Session, user_id: str, reason: str) -> dict[str, Any]:
    row = _row(db, user_id)
    if row is None or not row.photo:
        raise NotFound("no picture to remove")
    # The bytes are deleted, not hidden: a picture below the legal floor must not stay on Agora's disks.
    row.photo, row.photo_removed, row.photo_removed_reason, row.mode = None, True, reason[:300], "builder"
    row.photo_version += 1
    db.flush()
    return {"user_id": user_id, "removed": True}


# ---- what others see ---------------------------------------------------------------------------------------

def _visible_owner(db: Session, owner_id: str, viewer_id: str | None) -> User | None:
    owner = db.get(User, owner_id)
    if owner is None or owner.status != "active":
        return None
    if viewer_id and viewer_id != owner_id:
        try:
            from agora.modules.moderation import api as mod

            if mod.is_blocked(db, owner_id, viewer_id):
                return None
        except ImportError:
            pass
    return owner


def _photo_allowed(db: Session, owner_id: str, viewer_id: str | None) -> bool:
    if viewer_id == owner_id:
        return True
    if not viewer_id:
        return False
    try:
        from agora.modules.moderation import api as mod

        return mod.teen_pair_allowed(db, owner_id, viewer_id)
    except ImportError:
        return False  # without the rule for younger members, no picture is shown to others


def public_view(db: Session, owner_id: str, viewer_id: str | None) -> dict[str, Any] | None:
    """{user_id, mode: photo|builder, spec, photo_url|None}, or None when the viewer may not see this member."""
    if _visible_owner(db, owner_id, viewer_id) is None:
        return None
    row = _row(db, owner_id)
    spec = catalogue.clean(row.spec if row else None, owner_id)
    if row and row.mode == "photo" and row.photo and not row.photo_removed and _photo_allowed(db, owner_id, viewer_id):
        return {"user_id": owner_id, "mode": "photo", "spec": spec, "photo_url": _photo_url(row)}
    return {"user_id": owner_id, "mode": "builder", "spec": spec, "photo_url": None}


def photo_bytes(db: Session, owner_id: str, viewer_id: str | None) -> bytes:
    v = public_view(db, owner_id, viewer_id)
    row = _row(db, owner_id)
    if not v or v["mode"] != "photo" or row is None or row.photo is None:
        raise NotFound("no picture")
    return row.photo


def many(db: Session, owner_ids: list[str], viewer_id: str | None) -> dict[str, dict[str, Any] | None]:
    return {uid: public_view(db, uid, viewer_id) for uid in dict.fromkeys(i for i in owner_ids if i)}


# ---- export / erasure ------------------------------------------------------------------------------------

def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    row = _row(db, user_id)
    return {"mode": row.mode if row else "builder", "spec": catalogue.clean(row.spec if row else None, user_id),
            "has_photo": bool(row and row.photo),
            "photo_note": "Your picture is downloadable at /v1/avatars/me/photo." if row and row.photo else None}


def delete_user_data(db: Session, user_id: str) -> int:
    row = _row(db, user_id)
    if row is None:
        return 0
    db.delete(row)
    db.flush()
    return 1
