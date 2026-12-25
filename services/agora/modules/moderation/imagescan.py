"""Known-image check on uploads: is this picture already known as child sexual abuse material?

A matching service compares the picture with known material and answers yes or no; it does not judge new pictures. Off by
default (AGORA_IMAGE_SCAN=off); `arachnid` uses Arachnid Shield (Canadian Centre for Child Protection). While it is on, every
uploaded picture leaves the server for that check, so the privacy notice must say so before it is switched on.

`check_image` is the one entry point (moderation/api.py). It returns None when the picture may be used and raises otherwise:
- match: the picture is refused with a neutral message, kept encrypted under the evidence rules (evidence.py) and
  reported to staff as urgent. It is not published anywhere and staff screens never show it.
- the service does not answer, or is set up wrong: AGORA_IMAGE_SCAN_ON_ERROR=hold (default) refuses the upload for now and keeps
  nothing; `allow` lets it through and counts it in the moderation log.
While a match waits for staff, that member cannot add other pictures (nobody gets to try out which copies pass), and one
member can have at most PER_HOUR pictures checked in an hour.
A record is written in its own database session, so the refusal that follows cannot roll it back. The picture, its
fingerprint and the service's answer are never logged.
"""
from __future__ import annotations

import hashlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, Protocol

import httpx
from fastapi import HTTPException
from sqlalchemy import select

from agora.core.db import session_factory
from agora.core.errors import BadRequest

from . import settings

log = logging.getLogger("agora.moderation.imagescan")


@asynccontextmanager
async def at_start(_app: Any) -> AsyncIterator[None]:
    """Lifespan of the moderation router: say once, when the API starts, what the check does not see."""
    if settings.image_scan() != "off":
        log.warning("AGORA_IMAGE_SCAN is on: profile pictures and feed pictures are checked. NOT checked: figures in publishing, "
                    "files attached in chat, and pictures uploaded in the feed engine's own screens")
    yield


REFUSED = "this picture can't be used on Agora"
TRY_LATER = "pictures can't be checked right now; try again in a few minutes"
NO_MATCH = "no-known-match"
PER_HOUR = 120
TIMEOUT = httpx.Timeout(20.0, connect=5.0)
ARACHNID_URL = "https://shield.projectarachnid.com/v1/media/"


class ScanFailed(Exception):
    """The service gave no usable answer."""


@dataclass(frozen=True)
class ScanResult:
    match: bool
    label: str = ""  # the service's own category
    how: str = ""  # exact | near


class ImageScanner(Protocol):
    def scan(self, data: bytes, mime: str) -> ScanResult: ...  # raises ScanFailed


class ArachnidShield:
    """https://shield.projectarachnid.com, following its official client libraries: the bytes are posted with their type
    and HTTP basic sign-in; the answer carries `classification` and `match_type`."""

    def __init__(self, username: str, password: str, transport: httpx.BaseTransport | None = None) -> None:
        self._auth, self._transport = (username, password), transport

    def scan(self, data: bytes, mime: str) -> ScanResult:
        if not all(self._auth):
            raise ScanFailed("no sign-in configured")
        try:
            with httpx.Client(auth=self._auth, timeout=TIMEOUT, transport=self._transport, follow_redirects=False) as c:
                r = c.post(ARACHNID_URL, content=data, headers={"Content-Type": mime})
            body = r.json() if r.status_code == 200 else None
        except (httpx.HTTPError, ValueError) as exc:
            raise ScanFailed(type(exc).__name__) from None
        label = body.get("classification") if isinstance(body, dict) else None
        if not isinstance(label, str) or not label:
            raise ScanFailed(f"answer {r.status_code} without a result")
        return ScanResult(label != NO_MATCH, label, str(body.get("match_type") or ""))  # type: ignore[union-attr]


class FakeImageScanner:
    """Tests: `known` holds the pictures that match; `down` makes every scan fail."""

    def __init__(self, known: tuple[bytes, ...] = (), down: bool = False) -> None:
        self.known, self.down, self.calls = set(known), down, 0

    def scan(self, data: bytes, mime: str) -> ScanResult:
        self.calls += 1
        if self.down:
            raise ScanFailed("fake outage")
        return ScanResult(True, "csam", "exact") if data in self.known else ScanResult(False, NO_MATCH)


_scanner: ImageScanner | None = None


def set_scanner(scanner: ImageScanner | None) -> None:
    """Tests only."""
    global _scanner
    _scanner = scanner


def _get_scanner() -> ImageScanner:
    if _scanner is not None:
        return _scanner
    if settings.image_scan() == "arachnid":
        return ArachnidShield(*settings.image_scan_credentials())
    raise ScanFailed("unknown matching service in AGORA_IMAGE_SCAN")


def image_type(data: bytes) -> str:
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return "application/octet-stream"


def check_image(user_id: str, data: bytes, surface: str) -> None:
    """Before an uploaded picture is stored or sent on. `data`: the bytes as uploaded, before any re-encoding (a known
    picture is recognised best from its original). `surface`: feed | avatar | figure ... Blocking: in an async
    route run it in a worker thread; it uses no session of the caller."""
    if settings.image_scan() == "off":
        return
    _may_ask(user_id)
    mime = image_type(data)
    try:
        result = _get_scanner().scan(data, mime)
    except Exception as exc:  # noqa: BLE001 - whatever went wrong, the picture was not checked
        reason = str(exc) if isinstance(exc, ScanFailed) else type(exc).__name__
        log.error("image check failed surface=%s (%s)", surface, reason)
        if not settings.image_scan_allows_on_error():
            raise HTTPException(503, TRY_LATER, headers={"Retry-After": "300"}) from None
        _record_unchecked(user_id, surface)
        return
    if result.match:
        try:
            _hold(user_id, data, mime, surface, result)
        except Exception as exc:  # noqa: BLE001 - refused all the same
            log.critical("a matched picture was refused but could not be recorded (%s)", type(exc).__name__)
        raise BadRequest(REFUSED)


def _may_ask(user_id: str) -> None:
    from . import service
    from .models import Report

    with session_factory()() as db:
        if db.scalar(select(Report.id).where(Report.source == "system", Report.target_user_id == user_id, Report.status != "resolved",
                                             Report.target_id.startswith("image:", autoescape=True)).limit(1)) is not None:
            raise BadRequest(REFUSED)
        ok = service.allow_action(db, user_id, "image.check", PER_HOUR, 3600)
        db.commit()
    if not ok:
        raise HTTPException(429, "too many pictures, try again later")


def _hold(user_id: str, data: bytes, mime: str, surface: str, result: ScanResult) -> None:
    from . import evidence, service
    from .models import Evidence

    digest = hashlib.sha256(data).hexdigest()
    with session_factory()() as db:
        service.serialize(db, f"moderation.image:{user_id}:{digest}")
        if db.scalar(select(Evidence.id).where(Evidence.user_id == user_id, Evidence.digest == digest)) is None:
            rep = service.create_report(
                db, None, "other", f"image:{digest[:32]}", "minor",
                "An uploaded picture matched known child sexual abuse material and was not published. Do not try to view "
                "it. Follow the incident procedure.", target_user_id=user_id, source="system")
            evidence.store(db, rep, "image_match", "system",
                           {"state": evidence.KEPT, "surface": surface, "label": result.label, "match": result.how},
                           image=(data, mime), digest=digest)
        db.commit()


def _record_unchecked(user_id: str, surface: str) -> None:
    from . import service

    try:
        with session_factory()() as db:
            service.audit(db, "system", "image.unchecked", "user", user_id, {"surface": surface})
            db.commit()
    except Exception as exc:  # noqa: BLE001 - the operator chose to let uploads through
        log.warning("unchecked picture not counted (%s)", type(exc).__name__)
