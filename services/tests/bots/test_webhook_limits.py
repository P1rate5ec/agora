"""One slow or oddly addressed bot server cannot hold up a delivery."""
from __future__ import annotations

import threading
import time

import httpx
import pytest

from agora.modules.bots import webhook as w


@pytest.mark.parametrize("ip", ["2002:7f00:1::", "2002:a00:1::1", "2001:0:4136:e378:8000:63bf:3fff:fdd2", "192.0.2.1", "203.0.113.9"])
def test_tunnelled_and_unrouted_addresses_are_refused(ip):
    c = w.HttpWebhookClient(resolver=lambda _h: [ip], transport=httpx.MockTransport(lambda _r: httpx.Response(200)))
    assert c.send("https://bot.example.com/h", b"{}", {}).problem == "address"


def test_public_addresses_still_work():
    for ip in ("93.184.216.34", "2606:2800:220:1:248:1893:25c8:1946"):
        c = w.HttpWebhookClient(resolver=lambda _h, ip=ip: [ip], transport=httpx.MockTransport(lambda _r: httpx.Response(200)))
        assert c.send("https://bot.example.com/h", b"{}", {}).ok


def test_the_deadline_covers_the_wait_for_headers_and_slots_are_bounded(monkeypatch):
    monkeypatch.setattr(w, "TOTAL_TIMEOUT", 0.2)
    monkeypatch.setattr(w, "MAX_IN_FLIGHT", 1)
    release, calls = threading.Event(), []

    def stall(_req):
        calls.append(1)
        release.wait(10)
        return httpx.Response(200)

    c = w.HttpWebhookClient(resolver=lambda _h: ["93.184.216.34"], transport=httpx.MockTransport(stall))
    t0 = time.monotonic()
    r = c.send("https://bot.example.com/h", b"{}", {})
    assert (r.ok, r.problem, r.retry) == (False, "timeout", True) and time.monotonic() - t0 < 2
    assert c.send("https://bot.example.com/h", b"{}", {}).retry and len(calls) == 1  # the slow one still counts
    release.set()
    for _ in range(100):
        if c.send("https://bot.example.com/h", b"{}", {}).ok:
            break
        time.sleep(0.02)
    else:
        pytest.fail("the slot never came back")
