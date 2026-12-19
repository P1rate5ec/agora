"""Kimi audit C4 gate: a CARD REFUND is driven through pending -> failed -> retried -> paid -> returned.
A refund request is not a refund: the milestone is `refunded` only when the partner confirms it."""
import json

from agora.core import sideeffects
from agora.modules.escrow import api, providers, service
from agora.modules.escrow.models import EscrowPayout
from tests.conftest import auth
from tests.escrow.test_kimi_money import _accepted


def _funded(db, make_user, amounts=(1000,)):
    buyer, seller = make_user(), make_user()
    did = _accepted(db, buyer, seller, amounts)
    service.fund(db, did, buyer.id)
    api.mark_funded(db, did)
    return buyer, seller, did


def _event(client, row, event_id, status, typ="refund_updated", **extra):
    fake = providers.get_card_provider()
    raw = json.dumps({"type": typ, "object_id": row.provider_ref, "event_id": event_id, "status": status,
                      **extra}).encode()
    return client.post("/v1/escrow/webhooks/card", content=raw, headers={"X-Signature": fake.sign(raw)})


def _ms(db, did):
    db.expire_all()
    return service.milestones(db, did)[0]


def test_c4_card_refund_pending_failed_retry_paid_then_returned(client, db, make_user):
    fake = providers.get_card_provider()
    fake.refund_status_default = "pending"
    buyer, _seller, did = _funded(db, make_user)
    mid = service.milestones(db, did)[0].id
    api.refund_milestone(db, did, mid)
    db.commit()  # the outbox asks the partner; the partner accepts the refund but has not paid it back
    row = db.query(EscrowPayout).filter_by(milestone_id=mid).one()
    assert row.op == "refund" and row.status == "pending" and row.amount_minor == 1000
    assert _ms(db, did).state == "releasing" and service.get_deal(db, did).state != "closed"  # NOT refunded yet
    assert len([c for c in fake.calls if c[0] == "refund"]) == 1

    # still pending at the partner: nothing changes
    assert _event(client, row, "re_evt_0", "pending").status_code == 200
    assert _ms(db, did).state == "releasing"

    # the refund fails (e.g. the card was closed): payout_failed, the deal stays open; a duplicate changes nothing
    assert _event(client, row, "re_evt_1", "failed").status_code == 200
    assert _event(client, row, "re_evt_1", "failed").json().get("duplicate")
    assert _ms(db, did).state == "payout_failed" and service.get_deal(db, did).state != "closed"
    db.expire_all()
    assert db.get(EscrowPayout, row.id).status == "failed"
    # a stale "succeeded" for the failed refund is ignored: failed is terminal for that attempt
    _event(client, row, "re_evt_2", "succeeded")
    assert _ms(db, did).state == "payout_failed"
    # a failed refund is never turned into a release
    from agora.core.errors import Conflict
    from agora.modules.escrow import settlement

    try:
        settlement.approve_release(db, did, mid, buyer.id)
        raise AssertionError("a failed refund must not be releasable")
    except Conflict:
        db.rollback()

    # retry with a new idempotency key; this time the partner confirms at once
    fake.refund_status_default = "refunded"
    assert client.post(f"/v1/escrow/deals/{did}/milestones/{mid}/retry-payout", headers=auth(make_user())).status_code == 404
    r = client.post(f"/v1/escrow/deals/{did}/milestones/{mid}/retry-payout", headers=auth(buyer))
    assert r.status_code == 200, r.text
    assert _ms(db, did).state == "refunded"
    refund_keys = [k for k, v in fake._done.items() if any(o == "refund" and c is v for o, c in fake.calls)]
    assert len(refund_keys) == 2 and refund_keys[0] != refund_keys[1]  # one partner call per attempt, new key
    assert [c[1]["amount_minor"] for c in fake.calls if c[0] == "refund"] == [1000, 1000]

    # the confirmed refund comes back later (bank returned it): the milestone is not settled any more
    paid = db.query(EscrowPayout).filter_by(milestone_id=mid, status="paid").one()
    assert _event(client, paid, "re_evt_3", "failed").status_code == 200
    assert _ms(db, did).state == "payout_failed"
    db.expire_all()
    assert db.get(EscrowPayout, paid.id).status == "reversed"
    assert service.get_deal(db, did).state not in ("closed", "refunded")


def test_c4_card_refund_amount_mismatch_is_held(client, db, make_user):
    fake = providers.get_card_provider()
    fake.refund_status_default = "pending"
    _buyer, _seller, did = _funded(db, make_user)
    mid = service.milestones(db, did)[0].id
    api.refund_milestone(db, did, mid)
    db.commit()
    row = db.query(EscrowPayout).filter_by(milestone_id=mid).one()
    assert _event(client, row, "e1", "succeeded", amount_minor=1).json().get("held")
    assert _ms(db, did).state == "releasing"
    assert _event(client, row, "e2", "succeeded", amount_minor=1000).status_code == 200
    assert _ms(db, did).state == "refunded"


def test_c4_card_refund_poll_reports_failure(db, make_user):
    from datetime import timedelta

    from agora.core.ids import utcnow
    from agora.modules.escrow import rules

    fake = providers.get_card_provider()
    fake.refund_status_default = "pending"
    _buyer, _seller, did = _funded(db, make_user)
    mid = service.milestones(db, did)[0].id
    api.refund_milestone(db, did, mid)
    sideeffects.drain(db)
    row = db.query(EscrowPayout).filter_by(milestone_id=mid).one()
    fake.set_status(row.provider_ref, "failed")  # no webhook ever arrives
    acts = rules.tick(db, utcnow() + timedelta(hours=2))
    assert {"deal_id": did, "milestone_id": mid, "action": "payout_poll"} in acts
    sideeffects.drain(db)
    assert service.milestones(db, did)[0].state == "payout_failed"
