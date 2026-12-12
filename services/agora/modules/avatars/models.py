"""One row per member: which picture they show (builder avatar, uploaded photo or the default) and the parts."""
from __future__ import annotations

from sqlalchemy import Boolean, Integer, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column

from agora.core.db import Base, IdMixin, JSONType, TimestampMixin


class AvatarsAvatar(Base, IdMixin, TimestampMixin):
    __tablename__ = "avatars_avatars"

    user_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    mode: Mapped[str] = mapped_column(String(16), default="builder")  # builder | photo
    spec: Mapped[dict] = mapped_column(JSONType, default=dict)  # builder parts {slot: option id}
    # uploaded picture: a 512x512 WebP re-encoded from pixels only (no EXIF/GPS or any other metadata)
    photo: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    photo_version: Mapped[int] = mapped_column(Integer, default=0)
    photo_removed: Mapped[bool] = mapped_column(Boolean, default=False)  # removed by a moderator
    photo_removed_reason: Mapped[str] = mapped_column(String(300), default="")
    # Audit P2-7: who sees the uploaded picture. Same names and meaning as the profile's per-field levels
    # (public | followers | matches | private); NULL = the default (service.DEFAULT_PHOTO_VISIBILITY).
    photo_visibility: Mapped[str | None] = mapped_column(String(16), nullable=True)
