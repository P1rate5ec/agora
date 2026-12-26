"""The seams between money modules on real Postgres: racing deals, cancels, bank messages, staff clicks."""
import os
from datetime import timedelta

import pytest
from sqlalchemy import select

from agora.core import sideeffects
from agora.core.db import session_factory
from agora.core.ids import utcnow
from agora.modules.escrow import api as escrow
from agora.modules.escrow import service
from agora.modules.escrow.models import EscrowDeal
from agora.modules.ipregistry import api as ip
from agora.modules.payments import integrity, ledger, orders, staffwork
from agora.modules.payments.models import Checkout, LedgerTransaction, WebhookInbox
from agora.modules.payments.providers import get_provider
from agora.modules.surveys import service as surveys
from agora.modules.surveys.models import Survey
from tests.pg import test_r_money_orders as money

pytestmark = pytest.mark.skipif(not os.environ.get("AGORA_TEST_DATABASE_URL", "").startswith("postgresql"),
                                reason="needs Postgres")
_fresh, _race, _work = money._fresh, money._race, money._work


def _event(cid, kind, eid, amount, detail):
    """One signed partner message, through the inbox like the webhook route does."""
    import json

    from agora.modules.payments import inbox

    def go(s):
        fake = get_provider("fake")
        raw = json.dumps({"id": eid, "kind": kind, "checkout_id": cid, "currency": "CAD", "amount_minor": amount,
                          "detail": detail}).encode()
        row = inbox.store(s, "fake", raw, {"x-fake-signature": fake.sign(raw)})
        s.commit()
        inbox.process(s, row.id)
        s.commit()
        return s.get(WebhookInbox, row.id).status
    return go


def _title(db, owner):
    t = ip.create_title(db, owner.id, "dataset", "D", "a" * 64)
    db.commit()
    return t["id"]


def test_parallel_deals_move_exactly_their_part_and_shares_stay_whole(db, make_user):
    owner, buyers = make_user(), [make_user() for _ in range(3)]
    tid = _title(db, owner)
    moves = [(lambda s, b=b, k=k: ip.record_transfer(s, tid, owner.id, b.id, f"deal{k}", None, share_bps=2500))
             for k, b in enumerate(buyers) for _ in range(2)]  # every deal reports twice at once
    _race(*moves)
    db.expire_all()
    shares = {o["user_id"]: o["share_bps"] for o in ip.get_title(db, tid)["owners"]}
    assert shares == {owner.id: 2500, **{b.id: 2500 for b in buyers}}


def test_two_deals_cannot_sell_more_than_there_is(db, make_user):
    owner, x, y = make_user(), make_user(), make_user()
    tid = _title(db, owner)
    out = _race(*[lambda s, b=b, k=k: ip.record_transfer(s, tid, owner.id, b.id, k, None, share_bps=6000) for k, b in (("d1", x), ("d2", y))])
    assert sum(isinstance(o, Exception) for o in out) == 1, out
    db.expire_all()
    assert sorted(o["share_bps"] for o in ip.get_title(db, tid)["owners"]) == [4000, 6000]


@pytest.mark.parametrize("seed", range(4))
def test_cancel_draft_against_propose(db, make_user, seed):
    a, b = make_user(), make_user()
    did = escrow.create_deal(db, a.id, b.id, "deal", [{"amount_minor": 1000}])["id"]
    db.commit()
    rivals = [lambda s: escrow.cancel_draft(s, did, a.id), lambda s: service.propose(s, did, a.id)]
    out = _race(*(rivals if seed % 2 else rivals[::-1]))
    db.expire_all()
    assert sum(isinstance(o, Exception) for o in out) == 1, out
    assert db.get(EscrowDeal, did).state == ("cancelled" if isinstance(out[rivals.index(rivals[1]) if seed % 2 else 0], Exception) else "proposed")


def _live(db, owner):
    sid = money._draft(db, owner)
    cid = surveys.publish(db, sid, owner.id, "card")["checkout"]["checkout_id"]
    db.commit()
    _race(money._paid_event(cid, f"p{cid}"))
    _work()
    db.expire_all()
    assert db.get(Survey, sid).status == "live"
    return sid, cid


@pytest.mark.parametrize("seed", range(4))
def test_bank_messages_and_the_owner_closing_at_once(db, make_user, seed):
    """Opened, lost and close land together: the survey ends once, and nothing is paid back twice."""
    owner = make_user()
    sid, cid = _live(db, owner)
    rivals = [_event(cid, "dispute_open", f"o{seed}{cid}", None, "dp:needs_response"),
              _event(cid, "dispute_debit", f"d{seed}{cid}", 500, "dp:needs_response"),
              _event(cid, "dispute_closed", f"c{seed}{cid}", None, "dp:lost")]
    if seed % 2:
        rivals.append(lambda s: surveys.close(s, sid, owner.id))
    _race(*rivals)
    from agora.modules.payments import inbox

    with session_factory()() as s:
        inbox.process_pending(s, utcnow() + timedelta(minutes=1))
        s.commit()
    _work()
    _race(*[lambda s: sideeffects.run_pending(s, due_before=utcnow() + timedelta(days=1))] * 3)
    db.expire_all()
    assert db.get(Survey, sid).status == "closed" and get_provider("fake").refunds == []
    assert db.get(Checkout, cid).dispute_state == "lost" and integrity.check(db)["ok"]


def _failed_refund(db, owner):
    sid = money._draft(db, owner)
    cid = surveys.publish(db, sid, owner.id, "card")["checkout"]["checkout_id"]
    surveys.delete(db, sid, owner.id)
    db.commit()
    _race(money._paid_event(cid, f"p{cid}"))
    _work()
    db.expire_all()
    assert db.get(Checkout, cid).status == "refunded"
    return cid


def test_a_failed_refund_told_many_times_is_credited_once(db, make_user):
    cid = _failed_refund(db, make_user())
    _race(*[_event(cid, "refund_failed", f"rf{i % 2}{cid}", 500, "re_1:failed") for i in range(6)])
    db.expire_all()
    c = db.get(Checkout, cid)
    assert (c.refunded_minor, ledger.balance(db, c.wallet_id)) == (0, 500) and integrity.check(db)["ok"]
    held = db.scalars(select(WebhookInbox).where(WebhookInbox.kind == "refund_failed", WebhookInbox.status == "held")).all()
    assert len(held) == 1


def test_two_staff_decide_at_once_and_one_decision_counts(db, make_user):
    cid = _failed_refund(db, make_user())
    _race(_event(cid, "refund_failed", f"rf{cid}", 500, "re_1:failed"))
    row = db.scalars(select(WebhookInbox).where(WebhookInbox.kind == "refund_failed")).one().id
    out = _race(lambda s: staffwork.resolve_webhook(s, row, "retry", "again please") and "ok",
                lambda s: staffwork.resolve_webhook(s, row, "paid_by_hand", "bank transfer") and "ok",
                lambda s: orders.settle_orders(s, utcnow() + timedelta(hours=30)) and None)
    assert sum(isinstance(o, Exception) for o in out[:2]) == 1, out
    _work()
    db.expire_all()
    c = db.get(Checkout, cid)
    assert c.status == "refunded" and ledger.balance(db, c.wallet_id) == 0 and integrity.check(db)["ok"]
    assert len(get_provider("fake").refunds) == (2 if out[0] == "ok" else 1)
    assert len(db.scalars(select(LedgerTransaction).where(LedgerTransaction.memo == "refund did not arrive")).all()) == 1
