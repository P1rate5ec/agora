"""Review M5: picture decoding never holds the worker threads every sync route shares, and a full decode queue answers
at once (503 + Retry-After) instead of waiting."""
from __future__ import annotations

import io
import threading
import time

import anyio
import httpx
from PIL import Image

from agora.modules.avatars import service
from tests.conftest import auth


def _png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (64, 64), (10, 20, 30)).save(out, "PNG")
    return out.getvalue()


def test_slow_decodes_never_stall_sync_routes_and_overflow_is_refused_at_once(client, make_user, monkeypatch):
    """Gated, not wall-clock: every decode blocks until the test lets it go, so the read and the refusals are checked
    while every decode slot and queue place is provably taken. Requests enter and leave the database one at a time,
    because the test database is a single SQLite connection that two threads must not use at once."""
    users = [make_user(f"U{i}") for i in range(6)]
    reader = make_user("Reader")
    real = service.clean_picture
    gate = threading.Semaphore(0)
    in_decode = 0
    in_decode_lock = threading.Lock()

    def blocked(data: bytes) -> bytes:
        nonlocal in_decode
        with in_decode_lock:
            in_decode += 1
        assert gate.acquire(timeout=30), "the test never released the decode"
        return real(data)

    monkeypatch.setattr(service, "clean_picture", blocked)
    app = client.app
    png = _png()
    uploads: list[tuple[int, str | None]] = []
    seen: dict[str, object] = {}

    async def wait_until(cond) -> None:
        with anyio.fail_after(20):
            while not cond():
                await anyio.sleep(0.01)

    async def main() -> None:
        # Make the shared pool as small as the uploads, as 40 parallel uploads would make the default 40 tokens.
        anyio.to_thread.current_default_thread_limiter().total_tokens = 3
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as ac:
            async def upload(u) -> None:
                r = await ac.post("/v1/avatars/me/photo", files={"file": ("a.png", png, "image/png")}, headers=auth(u))
                uploads.append((r.status_code, r.headers.get("retry-after")))

            try:
                async with anyio.create_task_group() as tg:
                    # Each upload is decoding, queued for a decode, or answered before the next one starts.
                    for n, u in enumerate(users, start=1):
                        tg.start_soon(upload, u)
                        await wait_until(lambda n=n: service._pending + len(uploads) == n)
                    assert in_decode == service.DECODE_SLOTS and service._pending == service.DECODE_SLOTS + service.DECODE_QUEUE
                    # Every upload beyond slots + queue was answered while no decode had finished: no wait for a slot.
                    seen["answered_before_release"] = list(uploads)
                    # A sync route still answers promptly while the decodes hold their own executor.
                    t = time.perf_counter()
                    r = await ac.get("/v1/avatars/me", headers=auth(reader))
                    seen["read"] = (r.status_code, time.perf_counter() - t)
                    # Let the decodes finish one at a time, each upload storing its picture before the next.
                    for k in range(service.DECODE_SLOTS + service.DECODE_QUEUE):
                        done = len(uploads)
                        gate.release()
                        await wait_until(lambda done=done: len(uploads) == done + 1)
            finally:
                for _ in range(len(users)):
                    gate.release()

    anyio.run(main)
    early = seen["answered_before_release"]
    overflow = len(users) - service.DECODE_SLOTS - service.DECODE_QUEUE
    assert len(early) == overflow and all(c == 503 and ra == str(service.RETRY_AFTER) for c, ra in early), early  # type: ignore[arg-type,union-attr]
    status, took = seen["read"]  # type: ignore[misc]
    assert status == 200 and took < 1.0, took
    codes = sorted(c for c, _ in uploads)
    assert codes.count(200) == service.DECODE_SLOTS + service.DECODE_QUEUE and codes.count(503) == overflow, codes
