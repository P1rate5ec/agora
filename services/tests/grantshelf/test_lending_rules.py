"""Grant Shelf: who learns what, which key and which version a loan is locked to, and every way a loan can end."""
from __future__ import annotations

import hashlib
from datetime import timedelta

import pytest

from agora.core import events
from agora.core.ids import utcnow
from agora.modules.grantshelf import api
from agora.modules.grantshelf.models import GrantAccess, GrantApplication, GrantDoc, GrantLoan
from agora.modules.profile.models import Persona, Profile
from agora.modules.seal.models import Seal
from agora.modules.vault import keys
from agora.modules.vault import protocol as proto
from tests.conftest import auth

URL = "/v1/grantshelf"
APP = {"funder": "NSERC", "scheme": "Discovery", "year": 2023, "field": "biology", "outcome": "funded"}


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.setenv("AGORA_FLAG_GRANTSHELF", "1")


class World:
    def __init__(self, client, db, make_user):
        self.client, self.db, self.make_user = client, db, make_user
        self.lender, self.borrower = self.member("Lena Lender"), self.member("Boris Borrower")
        self.lpriv, self.lpub = self.key(self.lender)
        self.bpriv, self.bpub = self.key(self.borrower)
        self.app = self.call("post", "/applications", self.lender, APP, 201)["id"]
        self.k = self.upload()

    def member(self, name="Someone", **kw):
        u = self.make_user(name)
        self.db.add(Profile(user_id=u.id, display_name=name, fields=["biology"], career_stage="postdoc", **kw))
        self.db.commit()
        return u

    def key(self, u, expected=None):
        priv, pub = proto.generate_keypair()
        r = self.client.put("/v1/vault/keys/me", json={"public_key": pub, "expected_fingerprint": expected}, headers=auth(u))
        assert r.status_code == 200, r.text
        return priv, pub

    def call(self, method, path, who, body=None, status=200):
        kw = {"json": body} if body is not None else {}
        r = getattr(self.client, method)(URL + path, headers=auth(who), **kw)
        assert r.status_code == status, f"{path}: {r.status_code} {r.text}"
        return r.json()

    def upload(self, part="aims_page", text=b"Aims"):
        body, k = proto.encrypt_entry(text, self.lpub)
        body.pop("kind", None)
        self.call("put", f"/applications/{self.app}/docs/{part}", self.lender, {**body, "redaction_confirmed": True})
        return k

    def ask(self, who=None, status=201, **kw):
        return self.call("post", f"/applications/{self.app}/loans", who or self.borrower, {"part": "aims_page", **kw}, status)

    def approve(self, lid, status=200, pub=None, **kw):
        pub = pub or self.bpub
        return self.call("post", f"/loans/{lid}/approve", self.lender,
                         {"wrapped_key": proto.wrap_key(self.k, pub), "recipient_fingerprint": keys.fingerprint(pub), **kw}, status)

    def lend(self):
        lid = self.ask()["id"]
        self.approve(lid)
        self.call("post", f"/loans/{lid}/accept-terms", self.borrower)
        return lid

    def read(self, lid, status=200):
        return self.call("get", f"/loans/{lid}/content", self.borrower, status=status)


@pytest.fixture
def w(client, db, make_user) -> World:
    return World(client, db, make_user)


def test_search_does_not_say_who_lends_or_to_whom(w):
    w.db.add(Persona(user_id=w.lender.id, pen_name="Quiet Heron", enabled=True, show_badges=[]))
    w.db.commit()
    hit = w.call("get", "/search", w.borrower)[0]
    assert hit["lender"] is None and "audience" not in hit and "show_lender" not in hit
    w.call("patch", f"/applications/{w.app}", w.lender, {"show_lender": "pen_name"})
    hit = w.call("get", "/search", w.borrower)[0]
    assert hit["lender"]["pen_name"] == "Quiet Heron" and w.lender.id not in str(hit) and "persona_id" not in hit["lender"]
    assert "Lena" not in str(hit)


def test_search_wildcards_are_plain_text(w):
    assert w.call("get", "/search?funder=%25", w.borrower) == []
    assert len(w.call("get", "/search?funder=nse&year=2023", w.borrower)) == 1


def test_the_seal_is_salted_and_plain_hashes_are_refused(w):
    plain = hashlib.sha256(b"Aims").hexdigest()
    doc = w.db.query(GrantDoc).one()
    seal = w.db.get(Seal, doc.seal_id)
    assert seal.sha256 == doc.sha256 != plain and w.app not in str(seal.meta)
    legacy, _ = proto.encrypt_entry_legacy(b"Aims", w.lpub)
    w.call("put", f"/applications/{w.app}/docs/full_text", w.lender, {**legacy, "redaction_confirmed": True}, 422)
    body, _ = proto.encrypt_entry(b"Aims", w.lpub)
    w.call("put", f"/applications/{w.app}/docs/full_text", w.lender,
           {**body, "encrypted_meta": {**body["encrypted_meta"], "title": "plain"}, "redaction_confirmed": True}, 422)


def test_bad_details_are_refused(w):
    for bad in ({"year": utcnow().year + 5}, {"audience": {"scope": "career_stage"}}, {"audience": {"scope": "friends"}},
                {"audience": {"scope": "everyone", "note": "x"}}, {"funder": "  "}, {"show_lender": "name"}):
        w.call("post", "/applications", w.lender, {**APP, **bad}, 422)


def test_a_borrower_needs_a_key(w):
    nokey = w.member("No Key")
    assert "vault key" in w.ask(nokey, 409)["detail"]


def test_approval_is_tied_to_the_current_key(w):
    lid = w.ask()["id"]
    shown = w.call("get", f"/loans/{lid}/borrower-key", w.lender)
    assert shown["fingerprint"] == keys.fingerprint(w.bpub) and "user_id" not in shown
    old = w.bpub
    w.bpriv, w.bpub = w.key(w.borrower, keys.fingerprint(old))
    w.approve(lid, 409, pub=old)
    assert "recently" in w.approve(lid, 409)["detail"]
    w.approve(lid, acknowledge_key_change=True)
    w.call("get", f"/loans/{lid}/borrower-key", w.lender, status=409)  # nothing to decide any more


def test_a_key_change_during_a_loan_is_shown_and_can_be_asked_again(w):
    lid = w.lend()
    w.ask(status=409)
    w.bpriv, w.bpub = w.key(w.borrower, keys.fingerprint(w.bpub))
    assert w.call("get", "/loans/mine", w.borrower)[0]["key_changed"] is True
    assert w.ask()["state"] == "requested"
    states = {x["id"]: x["state"] for x in w.call("get", "/loans/mine", w.borrower)}
    assert states[lid] == "returned"


def test_replacing_a_text_ends_loans_of_the_old_one(w):
    lid = w.lend()
    w.read(lid)
    old_sha = w.db.query(GrantDoc).one().sha256
    old_key = w.k
    w.k = w.upload(text=b"Better redacted")
    w.read(lid, 410)
    lid2 = w.ask()["id"]
    # a lender page still holding the old key cannot approve with it
    w.call("post", f"/loans/{lid2}/approve", w.lender, {"wrapped_key": proto.wrap_key(old_key, w.bpub), "doc_sha256": old_sha}, 409)
    w.approve(lid2)


def test_removing_a_part_and_withdrawing_end_requests(w):
    w.upload("full_text")
    lid = w.ask()["id"]
    w.call("delete", f"/applications/{w.app}/docs/aims_page", w.borrower, status=404)
    w.call("delete", f"/applications/{w.app}/docs/aims_page", w.lender)
    assert w.call("get", "/search", w.borrower)[0]["offers"] == ["full_text"]
    w.approve(lid, 409)
    w.call("delete", f"/applications/{w.app}", w.lender)
    assert w.call("get", "/search", w.borrower) == [] and w.db.query(GrantDoc).count() == 0


def test_borrower_can_cancel_and_return(w):
    lid = w.ask()["id"]
    w.call("post", f"/loans/{lid}/return", w.lender, status=404)
    assert w.call("post", f"/loans/{lid}/return", w.borrower)["state"] == "cancelled"
    w.call("post", f"/loans/{lid}/return", w.borrower, status=409)
    w.approve(lid, 409)
    lid = w.lend()
    assert w.call("post", f"/loans/{lid}/return", w.borrower)["state"] == "returned"
    w.read(lid, 410)
    w.db.expire_all()
    assert w.db.get(GrantLoan, lid).wrapped_key is None


def test_only_running_loans_can_be_revoked(w):
    lid = w.ask()["id"]
    w.call("post", f"/loans/{lid}/revoke", w.lender, status=409)
    w.call("post", f"/loans/{lid}/decline", w.lender)
    w.call("post", f"/loans/{lid}/revoke", w.lender, status=409)
    assert w.call("get", "/loans/mine", w.borrower)[0]["state"] == "declined"


def test_banned_lender(w):
    lid = w.lend()
    w.lender.status = "banned"
    w.db.commit()
    w.read(lid, 410)
    assert w.call("get", "/search", w.borrower) == []
    w.call("post", f"/loans/{lid}/thanks", w.borrower, {"text": "hi"}, 409)


def test_expired_loans_cannot_be_accepted_or_opened(w):
    lid = w.ask()["id"]
    w.approve(lid)
    w.db.get(GrantLoan, lid).expires_at = utcnow() - timedelta(seconds=1)
    w.db.commit()
    w.call("post", f"/loans/{lid}/accept-terms", w.borrower, status=409)
    w.read(lid, 410)
    assert w.ask()["state"] == "requested"  # may ask again


def test_agents_cannot_lend_or_borrow(w):
    bot = w.make_user(is_agent=True)
    w.call("post", "/applications", bot, APP, 403)
    w.ask(bot, 403)


def test_daily_request_limit(w):
    for i in range(5):
        lid = w.ask()["id"]
        w.call("post", f"/loans/{lid}/return", w.borrower)
    w.ask(status=429)


def test_private_text_stays_out_of_notifications(w, monkeypatch):
    seen = []
    monkeypatch.setattr("agora.modules.grantshelf.loans.notify", lambda db, *a: seen.append(a))
    lid = w.ask(message="my secret plan")["id"]
    w.approve(lid)
    w.call("post", f"/loans/{lid}/accept-terms", w.borrower)
    w.call("post", f"/loans/{lid}/thanks", w.borrower, {"text": "private words"})
    assert [a[1] for a in seen] == ["grantshelf.request", "grantshelf.approved", "grantshelf.thanks"]
    assert "secret" not in str(seen) and "private words" not in str(seen) and w.borrower.id not in str(seen[0][1:])
    assert all(a[4]["link"].startswith("/grant-shelf?tab=") for a in seen)


def test_export_names_nobody_and_deletion_is_complete(w):
    w.read(w.lend())
    for who, other in ((w.lender, w.borrower), (w.borrower, w.lender)):
        assert other.id not in str(api.export_user_data(w.db, who.id))
    events.publish(w.db, "user.deleted", {"user_id": w.borrower.id})
    w.db.flush()
    assert (w.db.query(GrantLoan).count(), w.db.query(GrantAccess).count(), w.db.query(GrantDoc).count()) == (0, 0, 1)
    events.publish(w.db, "user.deleted", {"user_id": w.lender.id})
    w.db.flush()
    assert (w.db.query(GrantApplication).count(), w.db.query(GrantDoc).count()) == (0, 0)


def test_stats(w):
    w.read(w.lend())
    w.call("get", "/stats", w.lender, status=403)
    out = w.client.get(URL + "/stats", headers=auth(w.lender, "admin")).json()
    assert (out["loans_requested"], out["loans_approved"], out["loans_read"], out["thanks_sent"]) == (1, 1, 1, 0)


def test_off_with_the_vault(w, monkeypatch):
    monkeypatch.setenv("AGORA_FEATURE_VAULT", "off")
    from agora.core import release

    assert release.channel("grantshelf") == "off"


def test_the_same_approval_sent_twice_is_one_approval(w):
    lid = w.ask()["id"]
    body = {"wrapped_key": proto.wrap_key(w.k, w.bpub), "recipient_fingerprint": keys.fingerprint(w.bpub)}
    first = w.call("post", f"/loans/{lid}/approve", w.lender, body)
    assert w.call("post", f"/loans/{lid}/approve", w.lender, body)["expires_at"] == first["expires_at"]
    w.approve(lid, 409)  # another key is not a retry
    w.call("post", f"/loans/{lid}/revoke", w.lender)
    w.call("post", f"/loans/{lid}/approve", w.lender, body, 409)  # and it does not undo taking back
