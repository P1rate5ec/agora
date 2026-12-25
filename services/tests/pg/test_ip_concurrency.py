"""Seals, agreements and titles on real Postgres: simultaneous requests keep one chain and act exactly once."""
import os
import threading

import pytest

from agora.core.db import session_factory
from agora.core.groups import create_group
from agora.modules.notifications.models import NotificationItem as Notification
from agora.modules.seal import api as seal_api
from agora.modules.seal import member
from agora.modules.seal.models import ChainEntry, Seal

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")


def _race(n, fn):
    barrier, out = threading.Barrier(n), [None] * n

    def run(i):
        s = session_factory()()
        try:
            barrier.wait()
            out[i] = fn(s, i)
            s.commit()
        except Exception as exc:  # noqa: BLE001 - collected and asserted
            s.rollback()
            out[i] = exc
        finally:
            s.close()

    threads = [threading.Thread(target=run, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    return out


def _ok(out):
    bad = [o for o in out if isinstance(o, Exception)]
    assert not bad, bad


def test_concurrent_sealing_keeps_one_unbroken_chain(db, make_user):
    ids = [make_user().id for _ in range(12)]
    _ok(_race(12, lambda s, i: [seal_api.seal_payload(s, ids[i], f"{i}-{j}".encode(), "t") for j in range(3)]))
    r = seal_api.verify_chain(db)
    assert r["ok"] and r["length"] == 36 == db.query(Seal).count()
    assert sorted(e.seq for e in db.query(ChainEntry)) == list(range(1, 37))


def test_simultaneous_approvals_all_count_and_open_once(db, make_user):
    o, *people = [make_user() for _ in range(6)]
    create_group(db, "Lab", o.id, [p.id for p in people])
    db.commit()
    s = member.create(db, o.id, sha256=None, payload=b"x", kind="idea", title="", note="", meta={}, commit_alg="", salt=None,
                      release_policy={"type": "all_of", "approvers": [p.id for p in people]})
    db.commit()
    sid = s.id
    ids = [p.id for p in people]
    _ok(_race(5, lambda ses, i: member.approve(ses, sid, ids[i]) and None))
    db.expire_all()
    row = db.get(Seal, sid)
    assert len(row.approvals) == 5 and row.released_at is not None
    assert db.query(Notification).filter_by(user_id=o.id, kind="seal.released").count() == 1


def test_last_two_signatures_at_once_put_the_agreement_in_force_once(db, make_user):
    from agora.modules.ledger import agreements as ag
    from agora.modules.ledger.agreement_text import content_sha256
    from agora.modules.ledger.models import LedgerAgreement

    people = [make_user() for _ in range(6)]
    g = create_group(db, "Lab", people[0].id, [p.id for p in people[1:]])
    a = ag.create_agreement(db, g.id, people[0].id)
    ag.propose(db, a.id, people[0].id)
    db.commit()
    aid, ids = a.id, [p.id for p in people]
    text = content_sha256(a, ag._version(db, aid, 1))
    out = _race(6, lambda s, i: ag.sign(s, aid, ids[i], content_sha256=text))
    _ok(out)
    assert sum(o["activated"] for o in out) == 1
    db.expire_all()
    assert db.get(LedgerAgreement, aid).status == "active" and seal_api.verify_chain(db)["length"] == 1


def test_signing_races_with_asking_for_changes(db, make_user):
    from agora.modules.ledger import agreements as ag
    from agora.modules.ledger.agreement_text import content_sha256

    a, b = make_user(), make_user()
    g = create_group(db, "Lab", a.id, [b.id])
    x = ag.create_agreement(db, g.id, a.id)
    ag.propose(db, x.id, a.id)
    text = content_sha256(x, ag._version(db, x.id, 1))
    ag.sign(db, x.id, a.id, content_sha256=text)
    db.commit()
    xid, aid, bid = x.id, a.id, b.id
    _race(2, lambda s, i: ag.sign(s, xid, bid, content_sha256=text)["activated"] if i else ag.withdraw(s, xid, aid).status)
    db.expire_all()
    d = ag.agreement_dict(db, ag.get_agreement(db, xid, aid))
    v = d["versions"][0]
    assert (d["status"], v["status"], len(v["signed_by"])) in (("draft", "draft", 0), ("active", "active", 2))


def test_one_entry_gets_one_correction(db, make_user):
    from agora.modules.ledger import contributions as co

    a = make_user()
    g = create_group(db, "Lab", a.id)
    e = co.log_contribution(db, g.id, "p", a.id, "code", "x")
    db.commit()
    gid, aid, eid = g.id, a.id, e.id
    out = _race(5, lambda s, i: co.log_contribution(s, gid, "p", aid, "code", str(i), corrects_id=eid) and "ok")
    assert out.count("ok") == 1


def test_same_reviewer_twice_at_once_leaves_one_answer(db, make_user):
    from agora.modules.ledger import contributions as co
    from agora.modules.ledger.models import LedgerReview

    a, b = make_user(), make_user()
    g = create_group(db, "Lab", a.id, [b.id])
    e = co.log_contribution(db, g.id, "p", a.id, "code", "x")
    db.commit()
    eid, bid = e.id, b.id
    out = _race(5, lambda s, i: co.review(s, eid, bid, "confirm") and "ok")
    assert out.count("ok") == 1 and db.query(LedgerReview).count() == 1


def test_simultaneous_cosignatures_all_count(db, make_user):
    from agora.modules.ipregistry import api as ip

    people = [make_user() for _ in range(5)]
    t = ip.create_title(db, people[0].id, "code", "C", "a" * 64, [{"user_id": p.id, "share_bps": 2000} for p in people])
    db.commit()
    ids = [p.id for p in people]
    _ok(_race(5, lambda s, i: ip.cosign_title(s, t["id"], ids[i])["status"]))
    db.expire_all()
    assert ip.get_title(db, t["id"])["status"] == "confirmed"


def test_a_deal_moves_a_share_once_and_one_offer_is_taken_once(db, make_user):
    from agora.modules.ipregistry import api as ip
    from agora.modules.ipregistry import changes
    from agora.modules.ipregistry.models import IPEvent, IPTitle

    a, b, c = make_user(), make_user(), make_user()
    t = ip.create_title(db, a.id, "code", "C", "a" * 64)
    db.commit()
    tid, aid, bid = t["id"], a.id, b.id
    _ok(_race(5, lambda s, i: ip.record_transfer(s, tid, aid, bid, "deal", None)["event_id"]))
    db.expire_all()
    assert db.query(IPEvent).filter_by(title_id=tid, kind="transfer").count() == 1
    ch = changes.propose(db, db.get(IPTitle, tid), bid, "transfer", {"to_user_id": c.id, "share_bps": 3000})
    db.commit()
    chid, cid = ch.id, c.id
    out = _race(4, lambda s, i: changes.agree(s, chid, cid).status)
    assert out.count("done") == 1
    db.expire_all()
    assert {o["user_id"]: o["share_bps"] for o in ip.get_title(db, tid)["owners"]} == {bid: 7000, cid: 3000}


def test_contributors_answering_at_once_are_both_kept(client, db, make_user):
    from agora.modules.ipregistry.models import IPRecord
    from tests.conftest import auth

    people = [make_user() for _ in range(5)]
    r = client.post("/v1/ipregistry/records", headers=auth(people[0]), json={
        "kind": "code", "title": "S", "sha256": "a" * 64, "license": "MIT", "contributors": [{"user_id": p.id} for p in people[1:]]})
    rid = r.json()["id"]
    barrier, codes = threading.Barrier(4), []

    def go(u):
        barrier.wait()
        codes.append(client.post(f"/v1/ipregistry/records/{rid}/confirm", headers=auth(u)).status_code)

    threads = [threading.Thread(target=go, args=(p.id,)) for p in people[1:]]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    db.expire_all()
    assert codes == [200] * 4 and [c["state"] for c in db.get(IPRecord, rid).contributors] == ["confirmed"] * 4
