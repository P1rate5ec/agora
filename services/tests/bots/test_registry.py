"""Registering, changing and checking third-party bots."""
import json

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from agora.modules.bots import webhook
from agora.modules.staffaudit.models import StaffAccess
from tests.bots.helpers import URL, bot_row, install, register
from tests.conftest import auth

BAD_URLS = ["http://example.org/x", "https://localhost/x", "https://127.0.0.1/x", "https://10.0.0.5/x", "https://[::1]/x",
            "https://u:p@example.org/", "https://example.org:8443/x", "https://2130706433/", "https://0x7f.1/", "https://intranet/x",
            "https://db.internal/x", "https://printer.local/", "https://", "", "ftp://example.org", "https://exa mple.org/",
            "https://example.org:99999/", "https://169.254.169.254/latest", "javascript:alert(1)"]


@pytest.mark.parametrize("url", BAD_URLS)
def test_bad_addresses_are_refused_at_registration_and_on_edit(client, db, w, url):
    assert client.post("/v1/bots", json={"name": "Nope", "webhook_url": url}, headers=auth(w.a)).status_code == 400
    b = register(client, w.a)
    r = client.patch(f"/v1/bots/{b['id']}", json={"webhook_url": url, "description": "new"}, headers=auth(w.a))
    assert r.status_code == 400
    row = bot_row(db, b["id"])
    assert (row.webhook_url, row.description) == (URL, "")  # nothing half-changed


def test_agoras_own_servers_are_refused(monkeypatch):
    from agora.core.config import get_settings

    monkeypatch.setattr(get_settings(), "public_base_url", "https://api.agora.example")
    with pytest.raises(HTTPException, match="public server of yours"):
        webhook.validate_webhook_url("https://API.agora.example/v1/x")
    with pytest.raises(HTTPException, match="public server of yours"):  # the same host, written with the root dot
        webhook.validate_webhook_url("https://api.agora.example./v1/x")
    res = webhook.HttpWebhookClient(resolver=lambda h: ["93.184.216.34"]).send("https://api.agora.example/v1/x", b"{}", {})
    assert res.problem == "address"


def test_good_addresses(client, w):
    for i, url in enumerate(("https://example.org", "https://bot.example.org:443/hook?key=1", "https://93.184.216.34/x")):
        register(client, w.a, name=f"Good {i}", webhook_url=url, commands=[])


@pytest.mark.parametrize("name", ["Agora Support", "Official helper", "moderator", "Admin bot", "**bold**", "[x] y", "a\nb]", "@all", "!!"])
def test_names_that_mislead_or_break_out_are_refused(client, w, name):
    r = client.post("/v1/bots", json={"name": name, "webhook_url": URL}, headers=auth(w.a))
    assert r.status_code in (400, 409, 422), r.text


@pytest.mark.parametrize("commands,code", [(["two words"], 400), (["swap"], 409), ([f"c{i}" for i in range(11)], 400),
                                           (["/Help", "help"], 201)])
def test_commands(client, w, commands, code):
    r = client.post("/v1/bots", json={"name": "Helper", "webhook_url": URL, "commands": commands}, headers=auth(w.a))
    assert r.status_code == code
    if code == 201:
        assert r.json()["commands"] == ["help"]


def test_partial_edit_changes_only_what_was_sent(client, db, w):
    b = register(client, w.a, is_public=True, description="first")
    r = client.patch(f"/v1/bots/{b['id']}", json={"description": "second"}, headers=auth(w.a)).json()
    assert (r["description"], r["is_public"], r["commands"], r["webhook_url"]) == ("second", True, ["help"], URL)
    r = client.patch(f"/v1/bots/{b['id']}", json={"is_public": None, "commands": ["ask"]}, headers=auth(w.a)).json()
    assert (r["is_public"], r["commands"]) == (True, ["ask"])
    r = client.patch(f"/v1/bots/{b['id']}", json={"description": ""}, headers=auth(w.a)).json()
    assert r["description"] == ""
    assert client.patch(f"/v1/bots/{b['id']}", json={"status": "suspended"}, headers=auth(w.a)).status_code == 400
    assert client.patch(f"/v1/bots/{b['id']}", json={"status": "disabled"}, headers=auth(w.b)).status_code == 404


def test_many_registrations_in_a_day(client, w):
    for i in range(10):
        b = register(client, w.a, name=f"Bot {i}x", commands=[])
        client.delete(f"/v1/bots/{b['id']}", headers=auth(w.a))
    r = client.post("/v1/bots", json={"name": "Eleven", "webhook_url": URL}, headers=auth(w.a))
    assert r.status_code == 409 and "tomorrow" in r.json()["detail"]


def test_staff_review_and_stop(client, db, w, server):
    b = register(client, w.c, is_public=True)
    install(client, w, b["id"])
    staff = auth(w.b, "moderator")
    assert client.get("/v1/bots/review", headers=auth(w.a)).status_code == 403
    row = client.get("/v1/bots/review", headers=staff).json()[0]
    assert (row["owner_name"], row["webhook_host"], row["groups_count"]) == ("Cy", "bots.example.org", 1)
    r = client.post(f"/v1/bots/{b['id']}/review", json={"decision": "approved"}, headers=staff).json()
    assert r["review"]["label"] == "Checked by Agora"
    # an edit of what was checked asks for a new look
    r = client.patch(f"/v1/bots/{b['id']}", json={"webhook_url": "https://new.example.org/h"}, headers=auth(w.c)).json()
    assert r["review"]["state"] == "not_checked"
    client.post(f"/v1/bots/{b['id']}/review", json={"decision": "rejected", "note": "No privacy note"}, headers=staff)
    assert b["id"] not in json.dumps(client.get("/v1/bots/directory", headers=auth(w.a)).json())
    assert client.get(f"/v1/bots/groups/{w.g.id}", headers=auth(w.a)).json() == []  # its owner is not in this group
    client.patch(f"/v1/bots/{b['id']}", json={"description": "please"}, headers=auth(w.c))
    assert bot_row(db, b["id"]).review_state == "rejected"  # an edit does not undo it

    r = client.post(f"/v1/bots/{b['id']}/suspend", json={"reason": "It leaks messages"}, headers=staff).json()
    assert r["status_label"] == "Stopped by Agora"
    r = client.patch(f"/v1/bots/{b['id']}", json={"status": "active"}, headers=auth(w.c))
    assert r.status_code == 403
    mine = client.get("/v1/bots/mine", headers=auth(w.c)).json()[0]
    assert mine["can_enable"] is False and "Agora stopped this bot" in mine["status_reason"]
    client.post(f"/v1/bots/{b['id']}/unsuspend", headers=staff)
    assert client.patch(f"/v1/bots/{b['id']}", json={"status": "active"}, headers=auth(w.c)).json()["status"] == "active"
    own = register(client, w.b, name="Mine", is_public=True)
    assert client.post(f"/v1/bots/{own['id']}/review", json={"decision": "approved"}, headers=staff).status_code == 403
    assert client.post(f"/v1/bots/{own['id']}/unsuspend", headers=staff).status_code == 403
    db.expire_all()
    logged = db.execute(select(StaffAccess.action, StaffAccess.subject_user_ids, StaffAccess.reason)).all()
    assert ("bots.suspend", [w.c.id], "It leaks messages") in [tuple(r) for r in logged]
    assert {"bots.review", "bots.unsuspend"} <= {r.action for r in logged}  # every staff decision is in the staff log


def test_owner_view_and_public_view(client, w, server):
    b = register(client, w.a, is_public=True)
    mine = client.get(f"/v1/bots/{b['id']}", headers=auth(w.a)).json()
    assert mine["webhook_url"] == URL and mine["delivery_health"]["state"] == "unused"
    other = client.get(f"/v1/bots/{b['id']}", headers=auth(w.b)).json()
    assert "webhook_url" not in other and other["name"] == "Helper"
    private = register(client, w.a, name="Quiet", commands=[])
    assert client.get(f"/v1/bots/{private['id']}", headers=auth(w.b)).status_code == 404


def test_compressed_answers_are_not_opened():
    import gzip

    import httpx

    big = gzip.compress(b" " * 10_000_000)
    c = webhook.HttpWebhookClient(resolver=lambda h: ["93.184.216.34"], transport=httpx.MockTransport(
        lambda r: httpx.Response(200, content=big, headers={"content-encoding": "gzip"})))
    res = c.send("https://bot.example.com/h", b"{}", {})
    assert (res.ok, res.reply, res.problem) == (True, None, "bad_reply")


@pytest.mark.parametrize("code,retry", [(500, True), (503, True), (429, True), (404, False), (401, False)])
def test_which_answers_are_tried_again(code, retry):
    import httpx

    c = webhook.HttpWebhookClient(resolver=lambda h: ["93.184.216.34"],
                                  transport=httpx.MockTransport(lambda r: httpx.Response(code)))
    res = c.send("https://bot.example.com/h", b"{}", {})
    assert (res.ok, res.http_status, res.retry) == (False, code, retry)


def test_slow_name_lookup_stops_waiting(monkeypatch):
    import threading
    import time

    answer = threading.Event()
    monkeypatch.setattr(webhook, "DNS_TIMEOUT", 0.05)
    monkeypatch.setattr(webhook.socket, "getaddrinfo", lambda *a, **k: answer.wait(20))
    t = time.monotonic()
    assert webhook.resolve_public("slow.example.org") is None and time.monotonic() - t < 10
    answer.set()
