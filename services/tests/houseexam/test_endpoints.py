"""A model endpoint is an address a member typed in: it must never reach Agora's own network, and its key never leaves."""
from __future__ import annotations

import httpx
import pytest
from sqlalchemy import select

from agora.core.errors import BadRequest
from agora.modules.houseexam import outbound
from agora.modules.houseexam.models import Endpoint
from agora.modules.houseexam.runners import EndpointRunner
from tests.conftest import auth

from .helpers import E, network, setup

OK = {"choices": [{"message": {"content": "4"}}]}


def ask(handler, ips=("93.184.216.34",), style="openai", url="https://models.example.org"):
    with network(handler, ips):
        return EndpointRunner("e1", style, url, "m", api_key="sk-secret").answer("2+2")


@pytest.mark.parametrize("url", [
    "http://models.example.org", "ftp://models.example.org", "https://", "models.example.org", "https://u:p@models.example.org",
    "https://models.example.org?x=1", "https://models.example.org/#a", "https://models.example.org:22", "https://localhost",
    "https://intranet", "https://db.internal", "https://x.local", "https://127.0.0.1", "https://10.0.0.5", "https://169.254.169.254",
    "https://100.100.100.200", "https://[::1]", "https://[fd00::1]", "https://[::ffff:10.0.0.1]", "https://[64:ff9b::a00:1]",
    "https://[2002:a00:1::]", "https://0.0.0.0", "https://192.168.1.1", "https://models.example.org:99999", "https://[bad",
])
def test_addresses_refused_when_typed_in(url):
    with pytest.raises(BadRequest):
        outbound.clean_base_url(url)


def test_address_is_tidied():
    assert outbound.clean_base_url(" https://Models.Example.org./v1/ ") == "https://models.example.org"
    assert outbound.clean_base_url("https://example.org:8443/ai") == "https://example.org:8443/ai"


@pytest.mark.parametrize("ips", [("10.0.0.5",), ("93.184.216.34", "127.0.0.1"), ("169.254.169.254",), ("::1",),
                                 ("::ffff:192.168.0.1",), ("100.64.1.1",), ("fe80::1%eth0",), ()])
def test_a_name_that_leads_inside_is_refused_when_called(ips):
    calls = []
    with pytest.raises(outbound.EndpointError, match="public server"):
        ask(lambda r: calls.append(r) or httpx.Response(200, json=OK), ips)
    assert calls == []


def test_the_checked_address_is_the_one_connected_to_and_looked_up_once():
    lookups, seen = [], []
    outbound.set_transport(httpx.MockTransport(lambda r: seen.append(r) or httpx.Response(200, json=OK)))
    outbound.set_resolver(lambda h, p: lookups.append(h) or (["93.184.216.34"] if len(lookups) == 1 else ["127.0.0.1"]))
    try:
        assert EndpointRunner("e", "openai", "https://rebind.example.org", "m").answer("q") == "4"
    finally:
        outbound.set_transport(None)
        outbound.set_resolver(None)
    assert len(lookups) == 1 and seen[0].url.host == "93.184.216.34" and seen[0].headers["host"] == "rebind.example.org"
    assert seen[0].extensions["sni_hostname"] == "rebind.example.org" and "authorization" not in seen[0].headers


@pytest.mark.parametrize(("response", "words"), [
    (httpx.Response(302, headers={"location": "http://169.254.169.254/"}), "error \\(302\\)"),
    (httpx.Response(401, text="bad key sk-secret"), "access key"), (httpx.Response(429), "busy"),
    (httpx.Response(500, text="stack trace"), "error \\(500\\)"), (httpx.Response(200, text="<html>"), "could not read"),
    (httpx.Response(200, json=[1]), "could not read"), (httpx.Response(200, json={"choices": []}), "could not read"),
    (httpx.Response(200, json={"choices": [{"message": {"content": None}}]}), "could not read"),
    (httpx.Response(200, content=b"x" * (outbound.MAX_BYTES + 1)), "too large"),
])
def test_bad_answers_become_plain_sentences(response, words):
    calls = []
    with pytest.raises(outbound.EndpointError, match=words) as e:
        ask(lambda r: calls.append(r) or response)
    assert len(calls) == 1 and "sk-secret" not in str(e.value) and "example.org" not in str(e.value)


def test_network_errors_and_the_deadline(monkeypatch):
    def boom(r):
        raise httpx.ConnectError("https://models.example.org sk-secret")
    with pytest.raises(outbound.EndpointError, match="could not be reached") as e:
        ask(boom)
    assert "sk-secret" not in str(e.value)
    import time

    monkeypatch.setattr(outbound, "DEADLINE_S", 0.05)
    with pytest.raises(outbound.EndpointError, match="too long"):
        ask(lambda r: time.sleep(0.4) or httpx.Response(200, json=OK))


def test_anthropic_style():
    def server(r):
        assert r.url.path == "/v1/messages" and r.headers["x-api-key"] == "sk-secret"
        return httpx.Response(200, json={"content": [{"type": "text", "text": "fo"}, {"type": "text", "text": "ur"}, "junk"]})
    assert ask(server, style="anthropic") == "four"


def test_admin_manages_endpoints_and_the_key_never_comes_back(db, make_user, client, caplog):
    a, b, _o, _g, exam = setup(db, make_user, client)
    url = f"{E}/{exam['id']}/endpoints"
    body = {"label": "Ours", "base_url": "https://models.example.org", "model": "m", "api_key": "sk-very-secret"}
    assert client.post(url, json=body, headers=auth(b)).status_code == 403 == client.get(url, headers=auth(b)).status_code
    assert client.post(url, json={**body, "base_url": "https://10.1.2.3"}, headers=auth(a)).status_code == 400
    assert client.post(url, json={**body, "api_key": "a\r\nX-Evil: 1"}, headers=auth(a)).status_code == 400
    made = client.post(url, json=body, headers=auth(a))
    assert made.status_code == 200 and made.json()["has_key"] is True
    row = db.scalars(select(Endpoint)).one()
    assert "sk-very-secret" not in row.secret and row.secret
    detail = client.get(f"{E}/{exam['id']}", headers=auth(b)).text
    assert "sk-very-secret" not in made.text + detail + client.get(url, headers=auth(a)).text + caplog.text
    pid = made.json()["provider"]
    with network(lambda r: httpx.Response(200, json=OK)):
        assert client.post(f"{url}/{made.json()['id']}/check", headers=auth(a)).json() == {"ok": True, "message": ""}
    with network(lambda r: httpx.Response(403)):
        r = client.post(f"{url}/{made.json()['id']}/check", headers=auth(a)).json()
    assert r["ok"] is False and "access key" in r["message"]
    client.put(f"{E}/{exam['id']}/providers", json={"approved_providers": [pid, "builtin:fast"]}, headers=auth(a))
    assert client.delete(f"{url}/{made.json()['id']}", headers=auth(a)).status_code == 200
    db.expire_all()
    assert db.scalars(select(Endpoint)).one().secret == ""
    left = client.get(f"{E}/{exam['id']}", headers=auth(a)).json()
    assert left["approved_providers"] == ["builtin:fast"]
    assert client.delete(f"{url}/{made.json()['id']}", headers=auth(a)).status_code == 404


def test_another_groups_endpoint_cannot_be_used(db, make_user, client):
    from agora.core.groups import create_group

    a, _b, out, _g, exam = setup(db, make_user, client)
    g2 = create_group(db, "Other", out.id, [])
    db.commit()
    other = client.post(E, json={"group_id": g2.id, "title": "X"}, headers=auth(out)).json()
    ep = client.post(f"{E}/{other['id']}/endpoints", headers=auth(out),
                     json={"label": "Theirs", "base_url": "https://models.example.org", "model": "m"}).json()
    for bad in ([ep["provider"]], ["endpoint:nope"], ["builtin:huge"], ["openai"], [""]):
        r = client.put(f"{E}/{exam['id']}/providers", json={"approved_providers": bad}, headers=auth(a))
        assert r.status_code in (400, 404, 422), bad


def test_only_an_admin_approves_who_sees_the_questions(db, make_user, client):
    _a, b, _o, g, exam = setup(db, make_user, client)
    r = client.put(f"{E}/{exam['id']}/providers", json={"approved_providers": ["builtin:deep"]}, headers=auth(b))
    assert r.status_code == 403
    r = client.post(E, json={"group_id": g.id, "title": "Mine", "approved_providers": ["builtin:deep"]}, headers=auth(b))
    assert r.status_code == 403  # not by the back door of a new exam either
    assert client.post(E, json={"group_id": g.id, "title": "Mine"}, headers=auth(b)).status_code == 200
