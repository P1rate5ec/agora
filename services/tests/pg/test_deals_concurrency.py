"""Look, Then Pay and Idea Market on real Postgres: two taps, two people or two workers at the same moment."""
import os
import threading
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from agora.core.db import session_factory
from agora.core.ids import utcnow
from agora.modules.escrow import api as escrow
from agora.modules.escrow import compliance, providers
from agora.modules.escrow.models import EscrowDeal, EscrowEvent
from agora.modules.ideamarket import matches
from agora.modules.ideamarket import service as ideas
from agora.modules.ideamarket.models import Idea, IdeaMatch
from agora.modules.lookthenpay import checker, endings, listings
from agora.modules.lookthenpay import service as ltp
from agora.modules.lookthenpay.models import LtpPurchase
from tests.lookthenpay.helpers import LISTING, bought

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")


@pytest.fixture(autouse=True)
def _world(monkeypatch, tmp_path):
    providers.set_providers()
    compliance.set_config()
    checker.set_backends()
    monkeypatch.setenv("AGORA_FLAG_LOOKTHENPAY", "1")
    monkeypatch.setenv("AGORA_FLAG_IDEAMARKET", "1")
    monkeypatch.setenv("AGORA_LTP_HELD_DIR", str(tmp_path / "held"))
    yield
    providers.set_providers()
    checker.set_backends()


def race(*jobs):
    """Every job in its own transaction, started together. Returns results or exceptions, in order."""
    barrier, out = threading.Barrier(len(jobs)), [None] * len(jobs)

    def run(i):
        s = session_factory()()
        try:
            barrier.wait()
            out[i] = jobs[i](s)
            s.commit()
        except Exception as exc:  # noqa: BLE001 - collected and asserted
            s.rollback()
            out[i] = exc
        finally:
            s.close()

    threads = [threading.Thread(target=run, args=(i,)) for i in range(len(jobs))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    return out


def won(out):
    return [o for o in out if not isinstance(o, Exception)]


def no_crash(out):
    """Whoever loses gets a plain refusal, never a database error."""
    assert all(isinstance(o, HTTPException) for o in out if isinstance(o, Exception)), out


def an_idea(db, owner):
    idea = ideas.create_idea(db, owner.id, "Quieter fans", "Blades shaped like the feathers of an owl.",
                             "Serrate the trailing edge at one tenth of the chord.", ["acoustics"], {"amount_minor": 5000},
                             publish=True, acknowledged=True)
    db.commit()
    return idea.id


def a_match(db, owner, builder, accepted=True):
    m = matches.express_interest(db, an_idea(db, owner), builder.id, "I make fans")
    if accepted:
        matches.accept(db, m.id, owner.id)
    db.commit()
    return m.id, m.idea_id, m.agreement_sha256


# --- Idea Market ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("_again", range(5))
def test_two_signatures_at_once_are_both_kept(db, make_user, _again):
    a, b = make_user(), make_user()
    mid, iid, sha = a_match(db, a, b)
    out = race(lambda s: matches.sign(s, mid, a.id, sha).status, lambda s: matches.sign(s, mid, b.id, sha).status)
    assert sorted(out) == ["accepted", "signed"], out
    db.expire_all()
    assert db.get(IdeaMatch, mid).status == "signed" and db.get(Idea, iid).status == "matched"


def test_interest_twice_is_one_match(db, make_user):
    a, b = make_user(), make_user()
    iid = an_idea(db, a)
    out = race(*[lambda s: matches.express_interest(s, iid, b.id, "me").id] * 4)
    no_crash(out)
    assert len(won(out)) == 1
    assert db.query(IdeaMatch).filter_by(idea_id=iid).count() == 1


@pytest.mark.parametrize("_again", range(5))
def test_new_terms_against_a_signature(db, make_user, _again):
    """The signature counts for the text that was signed, or not at all."""
    a, b = make_user(), make_user()
    mid, _, sha = a_match(db, a, b)
    out = race(lambda s: matches.sign(s, mid, b.id, sha).status,
               lambda s: matches.propose_terms(s, mid, a.id, {"amount_minor": 9000}).status)
    no_crash(out)
    db.expire_all()
    m = db.get(IdeaMatch, mid)
    assert m.agreement_sha256 != sha and m.builder_signed_at is None


@pytest.mark.parametrize("_again", range(5))
def test_withdrawing_the_idea_while_the_last_signature_arrives(db, make_user, _again):
    a, b = make_user(), make_user()
    mid, iid, sha = a_match(db, a, b)
    matches.sign(db, mid, b.id, sha)
    db.commit()
    no_crash(race(lambda s: matches.sign(s, mid, a.id, sha).status, lambda s: ideas.withdraw(s, iid, a.id).status))
    db.expire_all()
    m = db.get(IdeaMatch, mid)
    assert m.status in ("signed", "expired") and db.get(Idea, iid).status in ("withdrawn", "matched")
    if m.status == "expired":
        assert ideas.read_full_text(db, db.get(Idea, iid), b.id) is None


def test_one_deal_card_for_two_taps(db, make_user):
    a, b = make_user(), make_user()
    mid, _, sha = a_match(db, a, b)
    for u in (a, b):
        matches.sign(db, mid, u.id, sha)
    db.commit()
    out = race(*[lambda s, u=u: matches.create_deal(s, mid, u.id).deal_id for u in (a, b, a, b)])
    assert len(set(out)) == 1 and won(out) == out, out
    assert db.query(EscrowDeal).filter_by(buyer_id=b.id).count() == 1


# --- Look, Then Pay --------------------------------------------------------------------------------------
def a_listing(db, seller):
    row = listings.create(db, seller.id, LISTING["title"], LISTING["descriptor"], LISTING["assertions"],
                          LISTING["artifact_sha256"], LISTING["price_minor"], LISTING["currency"])
    db.commit()
    return row.id


def test_asking_twice_is_one_purchase(db, make_user):
    seller, buyer = make_user(), make_user()
    lid = a_listing(db, seller)
    out = race(*[lambda s: ltp.start_purchase(s, lid, buyer.id).id] * 4)
    no_crash(out)
    assert len(set(won(out))) == 1 and db.query(LtpPurchase).filter_by(listing_id=lid).count() == 1


def test_a_listing_withdrawn_or_changed_while_it_is_bought(db, make_user):
    seller = make_user()

    def withdraw(s, i):
        listings.owned(s, i, seller.id, lock=True).state = "withdrawn"
        endings.cancel_waiting(s, i, seller.id)

    for change in (withdraw, lambda s, i: listings.edit(s, i, seller.id, {"price_minor": 900})):
        buyer, lid = make_user(), a_listing(db, seller)
        out = race(lambda s: ltp.start_purchase(s, lid, buyer.id, 1).id, lambda s, c=change, i=lid: str(c(s, i)))  # noqa: B023
        no_crash(out)
        if not isinstance(out[0], Exception):
            db.expire_all()
            assert db.get(LtpPurchase, out[0]).terms["price_minor"] == LISTING["price_minor"]


def test_the_check_pays_once(client, db, make_user):
    seller, buyer = make_user(), make_user()
    pid = bought(client, db, seller, buyer)
    db.commit()
    out = race(*[lambda s: ltp.run_check(s, pid, buyer.id).state] * 3)
    no_crash(out)
    db.expire_all()
    p = db.get(LtpPurchase, pid)
    assert p.state == "exchanged"
    assert [h["step"] for h in p.history].count("exchanged") == 1
    assert escrow.deal_status(db, p.deal_id)["state"] in ("closed", "released")


@pytest.mark.parametrize("_again", range(4))
def test_stop_against_check_ends_one_way(client, db, make_user, _again):
    seller, buyer = make_user(), make_user()
    pid = bought(client, db, seller, buyer)
    db.commit()
    no_crash(race(lambda s: ltp.run_check(s, pid, buyer.id).state, lambda s: endings.abandon(s, pid, seller.id).state))
    db.expire_all()
    p = db.get(LtpPurchase, pid)
    # a deal whose only milestone was paid back is closed too: look at the milestone
    paid = escrow.deal_status(db, p.deal_id)["milestones"][0]["state"]
    assert (p.state, paid) in {("exchanged", "released"), ("refunded", "refunded")}, (p.state, paid)
    with session_factory()() as s:
        done = [e.action for e in s.query(EscrowEvent).filter_by(deal_id=p.deal_id)]
    assert not ({"released", "refunded"} <= set(done)), done


def test_two_sweeps_and_a_check(client, db, make_user):
    seller, buyer = make_user(), make_user()
    pid = bought(client, db, seller, buyer)
    later = utcnow() + timedelta(days=15)
    db.commit()
    race(lambda s: endings.sweep(s, later), lambda s: endings.sweep(s, later), lambda s: ltp.run_check(s, pid, buyer.id).state)
    p = db.scalars(select(LtpPurchase).where(LtpPurchase.id == pid).execution_options(populate_existing=True)).one()
    assert p.state in ("exchanged", "refunded", "expired")
    assert [h["step"] for h in p.history].count("refunded") <= 1


def test_publishing_and_withdrawing_an_idea_at_once_leaves_one_clear_answer(db, make_user):
    owner = make_user()
    idea = ideas.create_idea(db, owner.id, "Quieter fans", "Blades shaped like the feathers of an owl.",
                             "Serrate the trailing edge at one tenth of the chord.", ["acoustics"], None)
    db.commit()
    iid, uid = idea.id, owner.id
    assert idea.status == "private"
    out = race(*[lambda s: ideas.publish(s, iid, uid, True), lambda s: ideas.withdraw(s, iid, uid)] * 2)
    assert won(out)
    db.expire_all()
    assert db.get(Idea, iid).status in ("sealed", "withdrawn")
