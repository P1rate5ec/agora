"""Avatar logic: builder parts, uploaded pictures (metadata stripped), who may see a picture, export and erasure.

Privacy: an uploaded picture of a younger member (13-17) is shown only to viewers the rule for younger members allows
(`moderation.api.teen_pair_allowed`); everyone else sees their builder avatar. Blocked pairs see nothing. Pictures
are re-encoded from pixels only, so EXIF/GPS, camera serials and every other piece of metadata are gone, and they are
never sent to an AI model.
"""
from __future__ import annotations

import asyncio
import io
import threading
import warnings
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from PIL import Image, ImageOps
from sqlalchemy import select
from sqlalchemy.orm import Session

from agora.core.errors import BadRequest, NotFound
from agora.core.models import User

from . import catalogue
from .models import AvatarsAvatar

MAX_BYTES = 8 * 1024 * 1024
# Audit P2-6: a 512x512 avatar never needs more than this; checked from the header before any pixel is decoded.
MAX_PIXELS = 16_000_000
# Pixels per byte of file above which a large picture is refused (a flat 40 MP PNG is ~1000 px/byte; photos are <20).
MAX_RATIO = 250
RATIO_FROM = 4_000_000  # the ratio rule applies only to pictures above this many pixels
DECODE_SLOTS = 2  # decodes at once per process; the rest wait DECODE_WAIT seconds, then get "busy"
DECODE_WAIT = 10.0
_DECODE = threading.BoundedSemaphore(DECODE_SLOTS)
# Review M5: uploads decode on their OWN small executor (never the shared worker threads every sync route uses), with
# at most DECODE_QUEUE more waiting; beyond that an upload is turned away at once (503 + Retry-After).
DECODE_QUEUE = 2
RETRY_AFTER = 30
_EXECUTOR = ThreadPoolExecutor(max_workers=DECODE_SLOTS, thread_name_prefix="avatar-decode")
_pending = 0
_pending_lock = threading.Lock()


class DecodeBusy(Exception):
    """Every decode slot and queue place is taken: answer 503 with Retry-After at once."""
SIZE = 512
# Audit P2-7: mirrors profile.service.LEVELS (profile.api does not expose them). "followers" here means connections
# only (the feed-follow lookup is a network call the image route must not make), which is stricter, never wider.
PHOTO_LEVELS = ("public", "followers", "matches", "private")
DEFAULT_PHOTO_VISIBILITY = "matches"  # connections only, for adults and younger members alike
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
            "photo_visibility": photo_visibility(db, user_id), "step": rank_step(db, user_id)}


def photo_visibility(db: Session, user_id: str) -> str:
    row = _row(db, user_id)
    return (row.photo_visibility if row and row.photo_visibility in PHOTO_LEVELS else None) or DEFAULT_PHOTO_VISIBILITY


def visibility_view(db: Session, user_id: str) -> dict[str, Any]:
    return {"photo_visibility": photo_visibility(db, user_id), "levels": list(PHOTO_LEVELS),
            "default": DEFAULT_PHOTO_VISIBILITY}


def set_photo_visibility(db: Session, user_id: str, level: str) -> dict[str, Any]:
    if level not in PHOTO_LEVELS:
        raise BadRequest("photo_visibility must be one of: " + ", ".join(PHOTO_LEVELS))
    row = _row(db, user_id, create=True)
    assert row is not None
    if photo_visibility(db, user_id) != level:
        row.photo_version += 1  # review L6: a new URL, so no copy made under the old level is reused
    row.photo_visibility = level
    db.flush()
    return visibility_view(db, user_id)


def cache_control(db: Session, owner_id: str) -> str:
    """Review L6: a picture is never served from a cache without asking Agora first, so making it private takes
    effect at once. A public picture may be kept but must be revalidated each time (`no-cache` + ETag, answered 304
    only after the viewer's right to see it is checked again); a restricted one is never stored."""
    return "private, no-cache" if photo_visibility(db, owner_id) == "public" else "private, no-store"


def etag(db: Session, owner_id: str) -> str:
    row = _row(db, owner_id)
    return f'"{row.photo_version if row else 0}-{photo_visibility(db, owner_id)}"'


def photo_url(user_id: str, version: int) -> str:
    return f"/v1/avatars/user/{user_id}/photo?v={version}"


def _photo_url(row: AvatarsAvatar) -> str:
    return photo_url(row.user_id, row.photo_version)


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


def _open_checked(data: bytes) -> Image.Image:
    """Open lazily (header only) and refuse anything too big before a pixel is decoded."""
    if not data:
        raise BadRequest("the file is empty")
    if len(data) > MAX_BYTES:
        raise BadRequest("pictures can be at most 8 MB")
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS  # Pillow's own bomb limit (warning above it, error above twice it)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            # The type comes from the content (magic bytes), never the file name or Content-Type, and only these
            # four decoders are even tried.
            img = Image.open(io.BytesIO(data), formats=sorted(FORMATS))
    except Exception as exc:
        raise BadRequest("that file is not a picture Agora can read, or it is too large") from exc
    if (img.format or "") not in FORMATS:
        raise BadRequest("use a JPEG, PNG, WebP or GIF picture")
    pixels = img.width * img.height
    if pixels > MAX_PIXELS or pixels <= 0:
        raise BadRequest("that picture is too large")
    if pixels > RATIO_FROM and pixels / len(data) > MAX_RATIO:
        raise BadRequest("that picture is too large")
    return img


def clean_picture(data: bytes) -> bytes:
    """A square 512x512 WebP rebuilt from pixels only. Size limits come first (header only), JPEGs decode at a
    reduced scale (draft), and every other picture is shrunk before the RGBA copy is made."""
    img = _open_checked(data)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            img.seek(0)  # an animated GIF keeps its first frame only
            if img.format == "JPEG":
                img.draft("RGB", (SIZE * 2, SIZE * 2))
            img.load()
    except BadRequest:
        raise
    except Exception as exc:
        raise BadRequest("that file is not a picture Agora can read") from exc
    img = ImageOps.exif_transpose(img)  # upright, then the EXIF that said how is dropped
    img.thumbnail((SIZE * 2, SIZE * 2), Image.Resampling.BOX)
    img = ImageOps.fit(img.convert("RGBA"), (SIZE, SIZE), method=Image.Resampling.LANCZOS)
    pixels = Image.frombytes(img.mode, img.size, img.tobytes())  # nothing from img.info can ride along
    out = io.BytesIO()
    pixels.save(out, "WEBP", quality=88)
    return out.getvalue()


def clean_picture_capped(data: bytes) -> bytes:
    """clean_picture with at most DECODE_SLOTS running at once in this process. Call from a worker thread."""
    if not _DECODE.acquire(timeout=DECODE_WAIT):
        raise BadRequest("Agora is busy processing pictures; try again in a minute")
    try:
        return clean_picture(data)
    finally:
        _DECODE.release()


async def clean_picture_async(data: bytes) -> bytes:
    """clean_picture on the dedicated decode executor. Raises DecodeBusy without waiting when it is full."""
    global _pending
    with _pending_lock:
        if _pending >= DECODE_SLOTS + DECODE_QUEUE:
            raise DecodeBusy()
        _pending += 1
    try:
        return await asyncio.get_running_loop().run_in_executor(_EXECUTOR, clean_picture, data)
    finally:
        with _pending_lock:
            _pending -= 1


def store_photo(db: Session, user_id: str, clean: bytes) -> dict[str, Any]:
    """Save an already cleaned picture (from clean_picture)."""
    row = _row(db, user_id, create=True)
    assert row is not None
    row.photo, row.photo_removed, row.photo_removed_reason = clean, False, ""
    row.photo_version += 1
    row.mode = "photo"
    db.flush()
    return own_view(db, user_id)


def upload_photo(db: Session, user_id: str, data: bytes) -> dict[str, Any]:
    """Synchronous path (scripts, tests). The route decodes in a worker thread and then calls store_photo."""
    return store_photo(db, user_id, clean_picture_capped(data))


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
    if viewer_id != owner_id:
        try:
            from agora.modules.moderation import api as mod
        except ImportError:
            return owner
        # the one rule for who may be shown (age-held or never checked accounts too), then blocks
        reachable = getattr(mod, "is_reachable", None)
        if (reachable is not None and not reachable(db, owner_id)) or (
                viewer_id and mod.is_blocked(db, owner_id, viewer_id)):
            return None
    return owner


def _connected(db: Session, a: str, b: str) -> bool:
    try:
        from agora.modules.requests import api as requests_api

        return bool(requests_api.are_connected(db, a, b))
    except Exception:  # noqa: BLE001 - requests missing: nobody counts as connected (fails closed)
        return False


def _photo_allowed(db: Session, owner_id: str, viewer_id: str | None) -> bool:
    """Owner always; otherwise the teen rule AND the owner's photo_visibility level (blocks are checked earlier)."""
    if viewer_id == owner_id:
        return True
    if not viewer_id:
        return False
    try:
        from agora.modules.moderation import api as mod

        if not mod.teen_pair_allowed(db, owner_id, viewer_id):
            return False
    except ImportError:
        return False  # without the rule for younger members, no picture is shown to others
    level = photo_visibility(db, owner_id)
    if level == "public":
        return True
    if level in ("followers", "matches"):
        return _connected(db, owner_id, viewer_id)
    return False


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
    """`public_view` for a list, in a fixed number of queries (batch.py)."""
    from . import batch

    return batch.many(db, owner_ids, viewer_id)


# ---- export / erasure ------------------------------------------------------------------------------------

def export_user_data(db: Session, user_id: str) -> dict[str, Any]:
    row = _row(db, user_id)
    return {"mode": row.mode if row else "builder", "spec": catalogue.clean(row.spec if row else None, user_id),
            "has_photo": bool(row and row.photo), "photo_visibility": photo_visibility(db, user_id),
            "photo_note": "Your picture is downloadable at /v1/avatars/me/photo." if row and row.photo else None}


def delete_user_data(db: Session, user_id: str) -> int:
    row = _row(db, user_id)
    if row is None:
        return 0
    db.delete(row)
    db.flush()
    return 1
