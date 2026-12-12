"""Third-pass audit P2-6: picture uploads are bounded before any pixel is decoded and decoded off the event loop."""
from __future__ import annotations

import asyncio
import inspect
import io
import time

import pytest
from PIL import Image

from agora.core.errors import BadRequest
from agora.modules.avatars import router as avatars_router
from agora.modules.avatars import service
from tests.conftest import auth


def _bomb_png(side: int = 6300) -> bytes:
    """About 40 megapixels (39.7 MP, the audit PoC; under the old limit) of one colour: a few tens of KB on disk, ~160 MB once decoded to RGBA."""
    out = io.BytesIO()
    Image.new("L", (side, side), 0).save(out, "PNG", optimize=True)
    return out.getvalue()


@pytest.fixture(scope="module")
def bomb() -> bytes:
    return _bomb_png()


def test_a_small_40_megapixel_png_is_refused_quickly(bomb, client, make_user):
    assert len(bomb) < 200_000
    t = time.perf_counter()
    with pytest.raises(BadRequest):
        service.clean_picture(bomb)
    assert time.perf_counter() - t < 0.3  # refused from the header, before decoding
    u = make_user()
    r = client.post("/v1/avatars/me/photo", files={"file": ("me.png", bomb, "image/png")}, headers=auth(u))
    assert r.status_code == 400


def test_pixel_limit_is_checked_from_the_header_without_decoding(monkeypatch):
    calls: list[str] = []
    real_load = Image.Image.load

    def spy(self):  # type: ignore[no-untyped-def]
        calls.append("load")
        return real_load(self)

    monkeypatch.setattr(Image.Image, "load", spy)
    out = io.BytesIO()
    Image.new("L", (service.MAX_PIXELS // 1000 + 1, 1001), 0).save(out, "PNG")
    calls.clear()  # saving the test picture loaded it; only clean_picture's own decoding counts
    with pytest.raises(BadRequest):
        service.clean_picture(out.getvalue())
    assert calls == []
    assert Image.MAX_IMAGE_PIXELS is not None and Image.MAX_IMAGE_PIXELS <= service.MAX_PIXELS


def test_highly_compressed_images_are_refused():
    out = io.BytesIO()
    Image.new("RGB", (3000, 2000), (10, 10, 10)).save(out, "PNG", optimize=True)  # 6 MP in a few KB
    with pytest.raises(BadRequest):
        service.clean_picture(out.getvalue())


def test_type_comes_from_the_content_not_the_name_or_header():
    out = io.BytesIO()
    Image.new("RGB", (64, 64), (1, 2, 3)).save(out, "BMP")  # a real image, but not an allowed format
    with pytest.raises(BadRequest):
        service.clean_picture(out.getvalue())
    jpg = io.BytesIO()
    Image.new("RGB", (640, 480), (200, 10, 10)).save(jpg, "JPEG")
    assert service.clean_picture(jpg.getvalue())[:4] == b"RIFF"  # served as WebP whatever the upload said


def test_decoding_runs_in_a_worker_thread_not_on_the_event_loop(client, make_user, monkeypatch):
    seen: list[bool] = []
    real = service.clean_picture

    def spy(data: bytes) -> bytes:
        try:
            asyncio.get_running_loop()
            seen.append(True)  # on the event loop: bad
        except RuntimeError:
            seen.append(False)
        return real(data)

    monkeypatch.setattr(service, "clean_picture", spy)
    jpg = io.BytesIO()
    Image.new("RGB", (640, 480), (200, 10, 10)).save(jpg, "JPEG")
    u = make_user()
    r = client.post("/v1/avatars/me/photo", files={"file": ("me.jpg", jpg.getvalue(), "image/jpeg")}, headers=auth(u))
    assert r.status_code == 200, r.text
    assert seen == [False]
    assert inspect.iscoroutinefunction(avatars_router.upload_photo)


def test_concurrent_decodes_are_capped(monkeypatch):
    assert service.DECODE_SLOTS >= 1
    monkeypatch.setattr(service, "_DECODE", __import__("threading").BoundedSemaphore(1))
    monkeypatch.setattr(service, "DECODE_WAIT", 0.05)
    service._DECODE.acquire()
    try:
        with pytest.raises(BadRequest):
            service.clean_picture_capped(b"x")
    finally:
        service._DECODE.release()
