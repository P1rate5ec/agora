"""Review M5: picture decoding never holds the worker threads every sync route shares, and a full decode queue answers
at once (503 + Retry-After) instead of waiting."""
from __future__ import annotations

import io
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
    users = [make_user(f"U{i}") for i in range(6)]
    reader = make_user("Reader")
    real = service.clean_picture

    def slow(data: bytes) -> bytes:
        time.sleep(1.5)
        return real(data)

    monkeypatch.setattr(service, "clean_picture", slow)
    app = client.app
    png = _png()
    results: dict[str, object] = {}

    async def main() -> None:
        # Make the shared pool as small as the uploads, as 40 parallel uploads would make the default 40 tokens.
        anyio.to_thread.current_default_thread_limiter().total_tokens = 3
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as ac:
            async def upload(u) -> None:
                r = await ac.post("/v1/avatars/me/photo", files={"file": ("a.png", png, "image/png")}, headers=auth(u))
                results.setdefault("uploads", []).append((r.status_code, r.headers.get("retry-after")))  # type: ignore[union-attr]

            async def read() -> None:
                await anyio.sleep(0.3)
                t = time.perf_counter()
                r = await ac.get("/v1/avatars/me", headers=auth(reader))
                results["read"] = (r.status_code, time.perf_counter() - t)

            async with anyio.create_task_group() as tg:
                for u in users:
                    tg.start_soon(upload, u)
                tg.start_soon(read)

    anyio.run(main)
    status, took = results["read"]  # type: ignore[misc]
    assert status == 200 and took < 1.0, took
    codes = sorted(c for c, _ in results["uploads"])  # type: ignore[union-attr]
    assert codes.count(200) == service.DECODE_SLOTS + service.DECODE_QUEUE
    busy = [ra for c, ra in results["uploads"] if c == 503]  # type: ignore[union-attr]
    assert busy and all(ra == str(service.RETRY_AFTER) for ra in busy)
