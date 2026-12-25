"""Sharing re-checked at every opening, honest lists and logs, delete semantics, and what the server refuses to store."""
from __future__ import annotations

import json
from datetime import timedelta

import pytest

from agora.core import events
from agora.core.ids import utcnow
from agora.modules.requests.models import Connection
from agora.modules.vault import api, protocol, service, wire
from agora.modules.vault.models import VaultAccess, VaultEntry, VaultShare
from tests.conftest import auth


class World:
    def __init__(self, client, db, make_user):
        self.client, self.db = client, db
        self.owner, self.friend = make_user("Owner"), make_user("Friend")
        self.opriv, self.opub = self.key(self.owner)
        self.fpriv, self.fpub = self.key(self.friend)
        self.connect()
        body, self.k = protocol.encrypt_entry(b"secret hypothesis", self.opub, title="T")
        self.body = body
        self.eid = client.post("/v1/vault/entries", json=body, headers=auth(self.owner)).json()["id"]

    def key(self, u):
        priv, pub = protocol.generate_keypair()
        assert self.client.put("/v1/vault/keys/me", json={"public_key": pub}, headers=auth(u)).status_code == 200
        return priv, pub

    def connect(self):
        a, b = sorted((self.owner.id, self.friend.id))
        self.db.add(Connection(user_a=a, user_b=b))
        self.db.commit()

    def share(self, **kw):
        body = {"recipient_id": self.friend.id, "wrapped_key": protocol.wrap_key(self.k, self.fpub), **kw}
        return self.client.post(f"/v1/vault/entries/{self.eid}/shares", json=body, headers=auth(self.owner))

    def open(self, sid):
        return self.client.get(f"/v1/vault/shares/{sid}/content", headers=auth(self.friend))

    def shares(self):
        return self.client.get(f"/v1/vault/entries/{self.eid}/shares", headers=auth(self.owner)).json()


@pytest.fixture
def w(client, db, make_user) -> World:
    return World(client, db, make_user)


def test_disconnecting_ends_access_and_the_owner_sees_it(w):
    sid = w.share().json()["id"]
    assert w.open(sid).status_code == 200
    w.db.query(Connection).delete()
    w.db.commit()
    assert w.open(sid).status_code == 410
    assert w.client.get("/v1/vault/shared-with-me", headers=auth(w.friend)).json() == []
    assert w.shares()[0]["state"] == "unavailable"
    log = w.client.get(f"/v1/vault/entries/{w.eid}/access-log", headers=auth(w.owner)).json()
    assert [a["action"] for a in log] == ["view", "denied_unavailable"]


def test_a_block_ends_shares_for_good(w):
    sid = w.share().json()["id"]
    events.publish(w.db, "moderation.blocked", {"blocker_id": w.friend.id, "blocked_id": w.owner.id})
    w.db.commit()
    w.db.query(Connection).delete()
    w.connect()  # unblocked and connected again later
    assert w.open(sid).status_code == 410 and w.shares()[0]["state"] == "revoked"


@pytest.mark.parametrize("status", ["banned", "deactivated"])
def test_share_of_an_inactive_owner_does_not_open(w, status):
    sid = w.share().json()["id"]
    w.owner.status = status
    w.db.commit()
    assert w.open(sid).status_code == 410


def test_sharing_again_replaces_the_earlier_share(w):
    first, second = w.share(expires_in_hours=720).json()["id"], w.share(expires_in_hours=1).json()["id"]
    assert w.open(first).status_code == 410 and w.open(second).status_code == 200
    assert [s["state"] for s in w.shares()] == ["active", "revoked"]


def test_lists_name_people_and_count_openings(w):
    sid = w.share().json()["id"]
    w.open(sid)
    w.open(sid)
    row = w.shares()[0]
    assert (row["recipient_name"], row["views"]) == ("Friend", 2) and row["last_viewed_at"]
    mine = w.client.get("/v1/vault/shared-with-me", headers=auth(w.friend)).json()[0]
    assert mine["owner_name"] == "Owner" and "wrapped_key" not in mine
    entry = w.client.get("/v1/vault/entries", headers=auth(w.owner)).json()[0]
    assert entry["active_shares"] == 1 and "ciphertext" not in entry
    k = protocol.unwrap_key(entry["owner_wrapped_key"], w.opriv)  # titles open without fetching the content
    assert protocol.decrypt_meta(entry["encrypted_meta"], k)["title"] == "T"


def test_list_pages(w):
    for _ in range(3):
        w.client.post("/v1/vault/entries", json=protocol.encrypt_entry(b"x", w.opub)[0], headers=auth(w.owner))
    ids = [w.client.get(f"/v1/vault/entries?limit=2&offset={o}", headers=auth(w.owner)).json() for o in (0, 2)]
    assert len({e["id"] for page in ids for e in page}) == 4
    assert w.client.get("/v1/vault/entries?limit=1000", headers=auth(w.owner)).status_code == 422


def test_deleting_an_entry_removes_shares_and_history(w):
    w.open(w.share().json()["id"])
    assert w.client.delete(f"/v1/vault/entries/{w.eid}", headers=auth(w.friend)).status_code == 404
    assert w.client.delete(f"/v1/vault/entries/{w.eid}", headers=auth(w.owner)).status_code == 200
    w.db.expire_all()
    assert not w.db.query(VaultShare).count() and not w.db.query(VaultAccess).count()


def test_deleting_the_viewer_leaves_no_trace_of_who(w):
    w.open(w.share().json()["id"])
    api.delete_user_data(w.db, w.friend.id)
    assert [a.user_id for a in w.db.query(VaultAccess)] == ["deleted"]


@pytest.mark.parametrize("change", [
    {"encrypted_meta": {"nonce": "AAAA", "ct": "AAAA", "title": "my plaintext title"}},
    {"owner_wrapped_key": {"v": 1, "epk": "a" * 43 + "=", "nonce": "AAAA", "ct": "AAAA", "note": "plaintext"}},
    {"owner_wrapped_key": {"v": 1, "epk": "a" * 43 + "=", "nonce": "AAAA", "ct": "A" * 4000}},
    {"encrypted_meta": {"nonce": "AAAA", "ct": "A" * (wire.MAX_META_B64 + 4)}},
    {"nonce": "not base64!"},
])
def test_only_opaque_protocol_data_is_stored(w, change):
    r = w.client.post("/v1/vault/entries", json={**w.body, **change}, headers=auth(w.owner))
    assert r.status_code == 422, r.text
    assert w.db.query(VaultEntry).count() == 1


def test_free_text_kind_is_not_kept(w):
    r = w.client.post("/v1/vault/entries", json={**w.body, "kind": "cure for gout"}, headers=auth(w.owner))
    assert r.json()["kind"] == "other"


def test_low_order_public_keys_are_refused(client, make_user):
    for raw in (b"\0" * 32, b"\1" + b"\0" * 31):  # every shared secret with these is zero: no secrecy at all
        r = client.put("/v1/vault/keys/me", json={"public_key": protocol.b64e(raw)}, headers=auth(make_user()))
        assert r.status_code == 422


def test_an_agent_cannot_add_share_or_open(w, make_user):
    bot = make_user(is_agent=True)
    assert w.client.post("/v1/vault/entries", json=w.body, headers=auth(bot)).status_code == 403
    assert w.client.get("/v1/vault/shares/x/content", headers=auth(bot)).status_code == 403


def test_entry_survives_a_failing_seal_and_is_sealed_later(w, monkeypatch):
    from agora.modules.seal import api as seal_api

    real = seal_api.seal_hash

    def boom(*a, **k):
        raise RuntimeError("provider down")

    monkeypatch.setattr(seal_api, "seal_hash", boom)
    r = w.client.post("/v1/vault/entries", json=w.body, headers=auth(w.owner))
    assert r.status_code == 200 and r.json()["seal_id"] is None and r.json()["timestamp"] is None
    eid = r.json()["id"]
    assert w.client.get(f"/v1/vault/entries/{eid}/proof", headers=auth(w.owner)).status_code == 404
    assert service.seal_pending(w.db) == 0
    monkeypatch.setattr(seal_api, "seal_hash", real)
    assert service.seal_pending(w.db) == 1 and service.seal_pending(w.db) == 0
    w.db.commit()
    assert w.client.get(f"/v1/vault/entries/{eid}/proof", headers=auth(w.owner)).status_code == 200


def test_export_works_while_seal_is_off(w, monkeypatch):
    monkeypatch.setenv("AGORA_FEATURE_SEAL", "off")
    out = api.export_user_data(w.db, w.owner.id)
    assert out["entries"][0]["timestamp"] is None and out["entries"][0]["ciphertext"]


def test_rewrap_after_a_key_change(w):
    new_priv, new_pub = protocol.generate_keypair()
    url = f"/v1/vault/entries/{w.eid}/owner-key"
    body = {"owner_wrapped_key": protocol.wrap_key(w.k, new_pub)}
    assert w.client.put(url, json=body, headers=auth(w.friend)).status_code == 404
    assert w.client.put(url, json={"owner_wrapped_key": {"v": 1}}, headers=auth(w.owner)).status_code == 422
    assert w.client.put(url, json=body, headers=auth(w.owner)).status_code == 200
    got = w.client.get(f"/v1/vault/entries/{w.eid}", headers=auth(w.owner)).json()
    k = protocol.unwrap_key(got["owner_wrapped_key"], new_priv)
    assert protocol.decrypt_entry(got["ciphertext"], got["nonce"], k) == b"secret hypothesis"
    assert got["sha256"] == w.body["sha256"]  # the seal still belongs to it


def test_limits_match_what_the_server_accepts(w):
    n = w.client.get("/v1/vault/limits", headers=auth(w.owner)).json()["max_content_bytes"]
    ok = w.client.post("/v1/vault/entries", json=protocol.encrypt_entry(b"x" * n, w.opub, "t" * 300)[0], headers=auth(w.owner))
    assert ok.status_code == 200
    too_big = protocol.encrypt_entry(b"x" * (n + wire.OVERHEAD), w.opub)[0]
    assert w.client.post("/v1/vault/entries", json=too_big, headers=auth(w.owner)).status_code in (413, 422)


def test_daily_share_limit(w, monkeypatch):
    monkeypatch.setattr(service, "SHARES_PER_DAY", 1)
    assert w.share().status_code == 200
    assert w.share().status_code == 429


def test_notifications_carry_no_content_and_open_the_right_screen(w, monkeypatch):
    seen = []
    monkeypatch.setattr(service, "notify", lambda db, uid, kind, title, body="", data=None: seen.append((uid, kind, title, body, data)))
    w.share()
    assert seen[0][:2] == (w.friend.id, "vault.shared") and seen[0][4]["link"] == "/vault?tab=shared"
    assert "hypothesis" not in json.dumps(seen)


def test_stats_are_counts_for_admins_only(w):
    w.open(w.share().json()["id"])
    assert w.client.get("/v1/vault/stats", headers=auth(w.owner)).status_code == 403
    out = w.client.get("/v1/vault/stats", headers=auth(w.owner, "admin")).json()
    assert (out["members_with_key"], out["entries_created"], out["shares_opened"]) == (2, 1, 1)
    assert all(isinstance(v, int) for v in out.values())


def test_expired_share_leaves_the_list(w):
    sid = w.share().json()["id"]
    w.db.get(VaultShare, sid).expires_at = utcnow() - timedelta(seconds=1)
    w.db.commit()
    assert w.client.get("/v1/vault/shared-with-me", headers=auth(w.friend)).json() == []
    assert w.open(sid).status_code == 410 and w.shares()[0]["state"] == "expired"
